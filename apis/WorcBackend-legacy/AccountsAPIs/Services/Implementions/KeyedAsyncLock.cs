using System.Collections.Concurrent;

namespace AccountsAPIs.Services;

internal sealed class KeyedAsyncLock
{
    private sealed class LockEntry
    {
        public SemaphoreSlim Semaphore { get; } = new(1, 1);
        public int References { get; set; }
        public bool Retired { get; set; }
    }

    private sealed class Lease(KeyedAsyncLock owner, string key, LockEntry entry) : IDisposable
    {
        private int _disposed;

        public void Dispose()
        {
            if (Interlocked.Exchange(ref _disposed, 1) == 0)
                owner.Release(key, entry);
        }
    }

    private readonly ConcurrentDictionary<string, LockEntry> _entries = new();

    public async Task<IDisposable> AcquireAsync(string key)
    {
        LockEntry entry;
        while (true)
        {
            entry = _entries.GetOrAdd(key, _ => new LockEntry());
            lock (entry)
            {
                if (!entry.Retired)
                {
                    entry.References++;
                    break;
                }
            }
        }

        await entry.Semaphore.WaitAsync();
        return new Lease(this, key, entry);
    }

    private void Release(string key, LockEntry entry)
    {
        lock (entry)
        {
            entry.References--;
            if (entry.References == 0)
            {
                entry.Retired = true;
                _entries.TryRemove(key, out _);
            }
        }

        entry.Semaphore.Release();
    }
}
