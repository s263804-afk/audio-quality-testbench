namespace AudioRenderer;

// AQ-001 laboratory implementation. Only --implementation regressed selects it.
internal static class ControlledRegression
{
    public static int Submit(byte[] block, int valid, bool atEnd)
    {
        if (atEnd) return valid;
        Array.Clear(block, valid, block.Length - valid);
        return block.Length;
    }
}
