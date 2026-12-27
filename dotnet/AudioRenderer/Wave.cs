using System.Text;
namespace AudioRenderer;

internal static class Wave
{
    public const int MaxBytes = 32 * 1024 * 1024;
    public static long PositionAtData(Stream stream)
    {
        using var reader = new BinaryReader(stream, Encoding.ASCII, leaveOpen: true);
        string Tag() => Encoding.ASCII.GetString(reader.ReadBytes(4));
        if (stream.Length > MaxBytes || Tag() != "RIFF" || reader.ReadUInt32() + 8L != stream.Length || Tag() != "WAVE")
            throw new InvalidDataException("Invalid RIFF/WAVE length or signature.");
        bool formatted = false;
        long start = 0, length = 0;
        while (stream.Position < stream.Length)
        {
            string tag = Tag();
            uint size = reader.ReadUInt32();
            long next = stream.Position + size + size % 2;
            if (next > stream.Length) throw new InvalidDataException("Truncated chunk.");
            if (tag == "fmt ")
            {
                if (formatted || size < 16 || reader.ReadUInt16() != 1 || reader.ReadUInt16() != 1
                    || reader.ReadUInt32() != 48000 || reader.ReadUInt32() != 96000
                    || reader.ReadUInt16() != 2 || reader.ReadUInt16() != 16)
                    throw new InvalidDataException("Expected 48 kHz mono PCM16.");
                formatted = true;
            }
            if (tag == "data")
            {
                if (start != 0 || size == 0 || size % 2 != 0) throw new InvalidDataException("Invalid PCM data extent.");
                start = stream.Position;
                length = size;
            }
            stream.Position = next;
        }
        if (!formatted || start == 0) throw new InvalidDataException("Missing format or data.");
        stream.Position = start;
        return length;
    }

    public static void WriteHeader(Stream output)
    {
        int bytes = checked((int)output.Length - 44);
        output.Position = 0;
        using var writer = new BinaryWriter(output, Encoding.ASCII, leaveOpen: true);
        writer.Write("RIFF"u8);
        writer.Write(36 + bytes);
        writer.Write("WAVEfmt "u8);
        writer.Write(16);
        writer.Write((short)1);
        writer.Write((short)1);
        writer.Write(48000);
        writer.Write(96000);
        writer.Write((short)2);
        writer.Write((short)16);
        writer.Write("data"u8);
        writer.Write(bytes);
    }
}
