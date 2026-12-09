namespace AspNetToolkit.Services;

/// <summary>
/// Decides whether a voice worker credential still belongs to a live call.
/// </summary>
public interface IVoiceWorkerCallGuard
{
    /// <summary>Returns true while the call of the credential's conversation is live for its user.</summary>
    Task<bool> IsCallLiveAsync(Guid conversationId, Guid userId);
}
