using Twilio.Clients;
using Twilio.Exceptions;
using Twilio.Rest.Api.V2010.Account;
using Twilio.Types;

namespace WorkspaceAPIs.Features.VoiceTelephony.Service;

/// <summary>The Twilio account values one escalation uses.</summary>
public sealed record TwilioAccount(string AccountSid, string AuthToken);

/// <summary>The outcome of placing one human leg.</summary>
public sealed record TwilioHumanLeg(string CallSid);

/// <summary>The dialed and presenting numbers recorded on one human leg.</summary>
public sealed record TwilioHumanLegDetail(string To, string From, string Status);

/// <summary>
/// Places and cancels the escalation human leg through Twilio. The REST client is built
/// per call from the tenant's vault credential so no shared static credential is ever used.
/// </summary>
public interface ITwilioVoiceClient
{
    /// <summary>Places one outbound call to the human destination.</summary>
    Task<TwilioHumanLeg> CreateHumanLegAsync(
        TwilioAccount account,
        string to,
        string from,
        string? dtmf,
        string briefingUrl,
        string statusUrl,
        CancellationToken cancellationToken = default);

    /// <summary>Reads the numbers recorded on one human leg, or null when unreadable.</summary>
    Task<TwilioHumanLegDetail?> GetHumanLegAsync(
        TwilioAccount account,
        string callSid,
        CancellationToken cancellationToken = default);

    /// <summary>Cancels one in-flight human leg.</summary>
    Task<bool> HangupAsync(
        TwilioAccount account,
        string callSid,
        CancellationToken cancellationToken = default);
}

/// <inheritdoc />
public sealed class TwilioVoiceClient : ITwilioVoiceClient
{
    /// <inheritdoc />
    public async Task<TwilioHumanLeg> CreateHumanLegAsync(
        TwilioAccount account,
        string to,
        string from,
        string? dtmf,
        string briefingUrl,
        string statusUrl,
        CancellationToken cancellationToken = default)
    {
        var client = new TwilioRestClient(account.AccountSid, account.AuthToken);
        var isSip = to.StartsWith("sip:", StringComparison.OrdinalIgnoreCase);
        var options = new CreateCallOptions(
            to: new PhoneNumber(to),
            from: new PhoneNumber(from))
        {
            Url = new Uri(briefingUrl),
            Method = Twilio.Http.HttpMethod.Post,
            StatusCallback = new Uri(statusUrl),
            StatusCallbackMethod = Twilio.Http.HttpMethod.Post,
            StatusCallbackEvent = ["completed"],
            Timeout = 30,
            // IMPORTANT NOTE: Twilio only sends in-band digits on a phone leg; a SIP leg
            // reaches its queue through the PBX and rejects the parameter.
            SendDigits = isSip || string.IsNullOrWhiteSpace(dtmf) ? null : dtmf,
        };

        var call = await AwaitWithCancellationAsync(
            CallResource.CreateAsync(options, client),
            cancellationToken);
        return new TwilioHumanLeg(call.Sid);
    }

    /// <inheritdoc />
    public async Task<TwilioHumanLegDetail?> GetHumanLegAsync(
        TwilioAccount account,
        string callSid,
        CancellationToken cancellationToken = default)
    {
        try
        {
            var client = new TwilioRestClient(account.AccountSid, account.AuthToken);
            var call = await AwaitWithCancellationAsync(
                CallResource.FetchAsync(new FetchCallOptions(callSid), client),
                cancellationToken);
            return new TwilioHumanLegDetail(
                call.To ?? string.Empty,
                call.From ?? string.Empty,
                call.Status?.ToString() ?? string.Empty);
        }
        catch (Exception exception) when (exception is ApiException or HttpRequestException)
        {
            return null;
        }
    }

    /// <inheritdoc />
    public async Task<bool> HangupAsync(
        TwilioAccount account,
        string callSid,
        CancellationToken cancellationToken = default)
    {
        try
        {
            var client = new TwilioRestClient(account.AccountSid, account.AuthToken);
            await AwaitWithCancellationAsync(
                CallResource.UpdateAsync(
                    new UpdateCallOptions(callSid) { Status = CallResource.UpdateStatusEnum.Canceled },
                    client),
                cancellationToken);
            return true;
        }
        catch (Exception exception) when (exception is ApiException or HttpRequestException)
        {
            return false;
        }
    }

    // IMPORTANT NOTE: the Twilio SDK has no cancellation overload; racing the request keeps
    // an aborted HTTP request from holding the worker's connection open.
    private static async Task<T> AwaitWithCancellationAsync<T>(
        Task<T> request,
        CancellationToken cancellationToken)
    {
        if (!cancellationToken.CanBeCanceled)
            return await request;

        var cancelled = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        await using var registration = cancellationToken.Register(() => cancelled.TrySetResult());
        if (await Task.WhenAny(request, cancelled.Task) != request)
            throw new OperationCanceledException(cancellationToken);

        return await request;
    }
}
