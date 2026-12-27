using System.Buffers.Binary;
using System.Text.Json;
using System.Text.Json.Serialization;
using AudioRenderer;

if (args is ["--identity"])
{
    Console.WriteLine(JsonSerializer.Serialize(new { program = "AudioRenderer", protocol = 1, runtime = Environment.Version.ToString() }));
    return 0;
}
try
{
    var cli = new Dictionary<string, string>();
    for (int i = 0; i < args.Length; i += 2)
        cli.Add(args[i], args[i + 1]);

    string mode = cli.GetValueOrDefault("--implementation", "fixed");
    if (mode is not ("fixed" or "reference" or "regressed"))
        throw new ArgumentException("Unknown implementation.");
    var options = new JsonSerializerOptions
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };
    Plan plan = JsonSerializer.Deserialize<Plan>(File.ReadAllText(cli["--plan"]), options)
        ?? throw new InvalidDataException("Empty plan.");
    using var source = File.OpenRead(cli["--input"]);
    long length = Wave.PositionAtData(source);
    plan.Validate(length);
    using var trace = new StreamWriter(new FileStream(cli["--trace"], FileMode.CreateNew));
    using var input = new FragmentStream(source, length, plan, trace);
    using var output = new FileStream(cli["--output"], FileMode.CreateNew);
    output.Position = 44;
    Renderer.Copy(input, output, plan, mode == "regressed");
    Wave.WriteHeader(output);
    trace.WriteLine(JsonSerializer.Serialize(new { kind = "complete", bytesRead = input.Consumed, bytesWritten = output.Length - 44, reads = input.Reads }));
    return 0;
}
catch (Exception error)
{
    Console.Error.WriteLine(error.Message);
    return 3;
}

namespace AudioRenderer
{
    public record Plan(int? Seed = null, int? Offset = null, int? Limit = null, int Maximum = 9600,
        double Gain = 1, int MuteStart = 0, int MuteEnd = 0)
    {
        public void Validate(long length)
        {
            if (Maximum is < 1 or > 9600 || (Offset == null) != (Limit == null)
                || Offset < 0 || Offset >= length || Limit is <= 0 or > 9600
                || !double.IsFinite(Gain) || Gain < 0 || Gain > 16
                || MuteStart < 0 || MuteEnd < MuteStart || MuteEnd > length / 2)
                throw new InvalidDataException("Invalid fragmentation, gain or mute range.");
        }
    }

    public sealed class FragmentStream(Stream source, long length, Plan plan, TextWriter trace) : Stream
    {
        private readonly Random? random = plan.Seed is int seed ? new Random(seed) : null;
        public long Consumed { get; private set; }
        public long Reads { get; private set; }
        public bool AtEnd => Consumed == length;
        public override int Read(byte[] buffer, int offset, int count)
        {
            long before = Consumed;
            int cap = (int)Math.Min(Math.Min(count, plan.Maximum), length - before);
            if (random != null && cap > 0) cap = random.Next(1, cap + 1);
            if (plan.Offset is int boundary && before <= boundary)
                cap = (int)Math.Min(cap, before == boundary ? plan.Limit!.Value : boundary - before);
            int received = source.Read(buffer, offset, cap);
            if (received == 0 && cap > 0) throw new EndOfStreamException("Truncated WAV data.");
            Consumed += received;
            if (++Reads <= 2048 || before == plan.Offset || AtEnd)
                trace.WriteLine(JsonSerializer.Serialize(new { before, after = Consumed, requested = count, returned = received }));
            return received;
        }
        public override bool CanRead => true;
        public override bool CanSeek => false;
        public override bool CanWrite => false;
        public override long Length => throw new NotSupportedException();
        public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
        public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
        public override void Flush() { }
        public override void SetLength(long value) => throw new NotSupportedException();
        public override void Write(byte[] buffer, int offset, int count) => throw new NotSupportedException();
    }

    public static class Renderer
    {
        public static void Copy(FragmentStream input, Stream output, Plan plan, bool controlledRegression)
        {
            byte[] buffer = new byte[9600];
            long frame = 0;
            while (true)
            {
                int filled = input.Read(buffer, 0, buffer.Length);
                if (filled == 0) return;
                if (controlledRegression)
                    filled = ControlledRegression.Submit(buffer, filled, input.AtEnd);
                else
                {
                    while (filled < buffer.Length)
                    {
                        int n = input.Read(buffer, filled, buffer.Length - filled);
                        if (n == 0) break;
                        filled += n;
                    }
                }
                if (filled % 2 != 0) throw new InvalidDataException("Incomplete final PCM sample.");
                for (int pos = 0; pos < filled; pos += 2, frame++)
                {
                    var bytes = buffer.AsSpan(pos, 2);
                    short sample = BinaryPrimitives.ReadInt16LittleEndian(bytes);
                    double value = frame >= plan.MuteStart && frame < plan.MuteEnd
                        ? 0 : Math.Round(sample * plan.Gain, MidpointRounding.ToEven);
                    BinaryPrimitives.WriteInt16LittleEndian(bytes, (short)Math.Clamp(value, short.MinValue, short.MaxValue));
                }
                if (output.Position + filled > Wave.MaxBytes + 44) throw new InvalidDataException("Output too large.");
                for (int pos = 0; pos < filled; pos += 960)
                    output.Write(buffer, pos, Math.Min(960, filled - pos));
            }
        }
    }
}
