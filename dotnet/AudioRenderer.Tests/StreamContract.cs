using AudioRenderer;

public class StreamContract
{
    [Theory]
    [InlineData(1)]
    [InlineData(3)]
    [InlineData(9599)]
    [InlineData(9600)]
    public void ReassemblesNonSeekableStream(int maximum)
    {
        byte[] source = new byte[19214];
        new Random(17).NextBytes(source);
        using var output = new MemoryStream();
        using var input = new FragmentStream(new MemoryStream(source), source.Length, new Plan(Maximum: maximum), TextWriter.Null);
        Assert.False(input.CanSeek);
        Renderer.Copy(input, output, new Plan(), false);
        Assert.Equal(source, output.ToArray());
    }

    [Fact]
    public void RejectsHalfSampleAtEof()
    {
        using var input = new FragmentStream(new MemoryStream([1, 2, 3]), 3, new Plan(), TextWriter.Null);
        Assert.Throws<InvalidDataException>(() => Renderer.Copy(input, Stream.Null, new Plan(), false));
    }

    [Fact]
    public void SaturatesAndMutesHalfOpenRange()
    {
        byte[] source = [255, 127, 0, 128, 10, 0, 4, 0];
        using var input = new FragmentStream(new MemoryStream(source), source.Length, new Plan(), TextWriter.Null);
        using var output = new MemoryStream();
        Renderer.Copy(input, output, new Plan(Gain: 2, MuteStart: 2, MuteEnd: 3), false);
        Assert.Equal(new byte[] { 255, 127, 0, 128, 0, 0, 8, 0 }, output.ToArray());
    }
}
