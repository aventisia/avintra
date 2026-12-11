namespace WorkspaceAPIs.Features.VoiceTelephony.Service;

/// <summary>
/// Counts public voice channel starts per partition in a rolling one-hour window.
/// </summary>
public interface IVoiceCallRateLimiter
{
    /// <summary>
    /// Records one start for the partition, returning false when the hourly limit is reached.
    /// </summary>
    bool TryAcquire(string partition, int limit);

    /// <summary>
    /// Returns one recorded start for the partition after the work it reserved did not happen.
    /// </summary>
    void Release(string partition);
}

/// <inheritdoc />
/// <remarks>
/// IMPORTANT NOTE: the phones and widget endpoints are anonymous, so the counter is process-local
/// by design; a much lower configured cap still bounds abuse, and the effective limit grows with
/// the number of API replicas.
/// </remarks>
public sealed class VoiceCallRateLimiter : IVoiceCallRateLimiter
{
    private const int CleanupThreshold = 1024;
    private static readonly TimeSpan Window = TimeSpan.FromHours(1);
    private static readonly TimeSpan CleanupInterval = TimeSpan.FromMinutes(1);

    private readonly object _gate = new();
    private readonly Dictionary<string, List<DateTimeOffset>> _entries = new(StringComparer.Ordinal);
    private DateTimeOffset _lastCleanup = DateTimeOffset.MinValue;

    /// <inheritdoc />
    public bool TryAcquire(string partition, int limit)
    {
        if (limit <= 0)
            return false;

        var now = DateTimeOffset.UtcNow;
        var windowStart = now - Window;

        lock (_gate)
        {
            if (!_entries.TryGetValue(partition, out var timestamps))
            {
                timestamps = new List<DateTimeOffset>();
                _entries[partition] = timestamps;
            }

            PruneExpired(timestamps, windowStart);
            if (timestamps.Count >= limit)
                return false;

            timestamps.Add(now);
            MaybeCleanup(now, windowStart);
            return true;
        }
    }

    /// <inheritdoc />
    public void Release(string partition)
    {
        lock (_gate)
        {
            if (!_entries.TryGetValue(partition, out var timestamps) || timestamps.Count == 0)
                return;

            timestamps.RemoveAt(timestamps.Count - 1);
            if (timestamps.Count == 0)
                _entries.Remove(partition);
        }
    }

    private static void PruneExpired(List<DateTimeOffset> timestamps, DateTimeOffset windowStart)
    {
        var expired = 0;
        while (expired < timestamps.Count && timestamps[expired] <= windowStart)
            expired++;

        if (expired > 0)
            timestamps.RemoveRange(0, expired);
    }

    private void MaybeCleanup(DateTimeOffset now, DateTimeOffset windowStart)
    {
        if (_entries.Count <= CleanupThreshold || now - _lastCleanup < CleanupInterval)
            return;

        // IMPORTANT NOTE: pruning every partition on each start would make a call start
        // O(partitions), so the full scan runs at most once per cleanup interval.
        _lastCleanup = now;
        foreach (var partition in _entries.Keys.ToList())
        {
            var timestamps = _entries[partition];
            PruneExpired(timestamps, windowStart);
            if (timestamps.Count == 0)
                _entries.Remove(partition);
        }
    }
}
