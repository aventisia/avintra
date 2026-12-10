using System.Security;
using Twilio.Exceptions;
using WorkspaceAPIs.Features.VoiceTelephony.DTOs;

namespace WorkspaceAPIs.Features.VoiceTelephony.Service;

/// <summary>
/// Reads the VoiceAgent's Twilio telephony values and places or cancels the escalation human leg.
/// </summary>
public interface IVoiceTelephonyService
{
    /// <summary>Starts one escalation leg through Twilio for the worker's conversation.</summary>
    Task<ServiceResponse<VoiceTransferStartDto>> InsertTransferAsync(
        InsertVoiceTransferDto insertVoiceTransferDto,
        CancellationToken cancellationToken = default);

    /// <summary>Cancels the in-flight escalation human leg.</summary>
    Task<ServiceResponse<bool>> DeleteTransferAsync(
        DeleteVoiceTransferDto deleteVoiceTransferDto,
        CancellationToken cancellationToken = default);

    /// <summary>Returns the Twilio auth token for one vault credential, or null when unusable.</summary>
    Task<string?> GetTwilioAuthTokenAsync(
        Guid tenantId,
        string credentialName,
        CancellationToken cancellationToken = default);

    /// <summary>Builds the TwiML that briefs the human and asks them to accept.</summary>
    string BuildBriefingTwiML(VoiceTelephonyToken telephonyToken, string transferToken);

    /// <summary>Builds the TwiML that bridges an accepted human to the media gateway.</summary>
    string BuildAcceptTwiML(VoiceTelephonyToken telephonyToken, string transferToken, string? digits);
}

/// <inheritdoc />
public sealed class VoiceTelephonyService : IVoiceTelephonyService
{
    private const string Phone = "phone";
    private const string Sip = "sip";
    private const string WorkerScope = "voice-worker";

    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly IStringEncryptionService _stringEncryptionService;
    private readonly ITwilioVoiceClient _twilioVoiceClient;
    private readonly ILogger<VoiceTelephonyService> _logger;
    private readonly string _scope;
    private readonly Guid _conversationIdClaim;
    private readonly string _roomNameClaim;

    /// <summary>Initializes the telephony service.</summary>
    public VoiceTelephonyService(
        IUnitOfWork unitOfWork,
        ICurrentTenantService currentTenantService,
        EnvironmentConfig environmentConfig,
        IStringEncryptionService stringEncryptionService,
        ITwilioVoiceClient twilioVoiceClient,
        ILogger<VoiceTelephonyService> logger,
        IHttpContextAccessor httpContextAccessor)
    {
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _environmentConfig = environmentConfig;
        _stringEncryptionService = stringEncryptionService;
        _twilioVoiceClient = twilioVoiceClient;
        _logger = logger;

        var user = httpContextAccessor.HttpContext?.User;
        _scope = user?.FindFirstValue("scope") ?? string.Empty;
        _conversationIdClaim = Guid.TryParse(user?.FindFirstValue("conversation_id"), out var conversationId)
            ? conversationId
            : Guid.Empty;
        _roomNameClaim = user?.FindFirstValue("room_name")?.Trim() ?? string.Empty;
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<VoiceTransferStartDto>> InsertTransferAsync(
        InsertVoiceTransferDto insertVoiceTransferDto,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<VoiceTransferStartDto>.Create(
            "Failed to start transfer.",
            500);

        var roomName = insertVoiceTransferDto.RoomName?.Trim() ?? string.Empty;
        var callerIdentity = insertVoiceTransferDto.CallerIdentity?.Trim() ?? string.Empty;
        if (!IsWorkerRequestForConversation(insertVoiceTransferDto.ConversationId, roomName))
            return serviceResponse.Update("This worker credential is not bound to the conversation.", 403);

        var destinationType = insertVoiceTransferDto.DestinationType?.Trim().ToLowerInvariant() ?? string.Empty;
        var destination = insertVoiceTransferDto.Destination?.Trim() ?? string.Empty;
        var destinationMissing = new VoiceTransferStartDto { Code = "destination_missing" };

        if (destinationType == Phone)
        {
            if (!SipDestinationHelper.IsE164(destination))
                return serviceResponse.Update("Phone destination is missing.", 200, destinationMissing);
        }
        else if (destinationType == Sip)
        {
            if (!IsSipUri(destination))
                return serviceResponse.Update("SIP destination is missing.", 200, destinationMissing);
        }
        else
        {
            return serviceResponse.Update("Destination type must be phone or sip.", 200, destinationMissing);
        }

        if (!string.IsNullOrEmpty(insertVoiceTransferDto.Dtmf) &&
            !SipDestinationHelper.IsValidDtmf(insertVoiceTransferDto.Dtmf))
            return serviceResponse.Update(
                $"DTMF must use digits, * and #, with w pauses, and be at most {SipDestinationHelper.MaxDtmfLength} characters.",
                200,
                new VoiceTransferStartDto { Code = "dtmf_invalid" });

        var tenantId = _currentTenantService.CurrentTenantId;
        var agentTelephony = await LoadTelephonyConfigAsync(
            tenantId,
            insertVoiceTransferDto.ConversationId,
            cancellationToken);
        var telephony = agentTelephony?.Telephony;

        if (!IsConfiguredDestination(agentTelephony?.Escalation, destinationType, destination, telephony))
            return serviceResponse.Update(
                "Destination is not part of the agent's escalation rules.",
                200,
                destinationMissing);

        var configErrorCode = destinationType == Phone ? "telephony_not_configured" : "sip_not_configured";
        var fromNumber = destinationType == Phone
            ? telephony?.CallerIdNumber ?? string.Empty
            : telephony?.SipFromNumber ?? string.Empty;

        if (telephony is null || string.IsNullOrWhiteSpace(telephony.CredentialName) || !SipDestinationHelper.IsE164(fromNumber))
            return serviceResponse.Update(
                destinationType == Phone ? "Phone telephony is not configured." : "SIP telephony is not configured.",
                200,
                new VoiceTransferStartDto { Code = configErrorCode });

        var account = await ResolveTwilioAccountAsync(telephony.CredentialName, tenantId, cancellationToken);
        if (account is null)
            return serviceResponse.Update(
                destinationType == Phone ? "Phone telephony is not configured." : "SIP telephony is not configured.",
                200,
                new VoiceTransferStartDto { Code = configErrorCode });

        var summary = TrimBriefing(insertVoiceTransferDto.Summary);
        var transferId = Guid.NewGuid();
        var (transferToken, _) = VoiceStreamTokenHelper.CreateTransferToken(
            _environmentConfig,
            tenantId,
            insertVoiceTransferDto.ConversationId,
            roomName,
            summary,
            callerIdentity,
            telephony.CredentialName,
            transferId);

        var baseUrl = _environmentConfig.VoiceTelephonyPublicBaseUrl.TrimEnd('/');
        var briefingUrl = $"{baseUrl}/assist/voice/telephony/briefing/{transferToken}";
        var statusUrl = $"{baseUrl}/assist/voice/telephony/status/{transferToken}";
        var dtmf = string.IsNullOrEmpty(insertVoiceTransferDto.Dtmf) ? null : insertVoiceTransferDto.Dtmf;

        try
        {
            var humanLeg = await _twilioVoiceClient.CreateHumanLegAsync(
                account,
                destination,
                fromNumber,
                dtmf,
                briefingUrl,
                statusUrl,
                cancellationToken);

            return serviceResponse.Update("Transfer started.", 200, new VoiceTransferStartDto
            {
                Code = "dialing",
                TransferToken = transferToken,
                TransferId = transferId.ToString(),
                CallSid = humanLeg.CallSid,
            });
        }
        catch (ApiException exception)
        {
            _logger.LogWarning(
                "Twilio rejected the {DestinationType} transfer for conversation {ConversationId}. status={Status}",
                destinationType,
                insertVoiceTransferDto.ConversationId,
                exception.Status);
            return serviceResponse.Update(
                "Twilio rejected the transfer.",
                200,
                new VoiceTransferStartDto { Code = destinationType == Phone ? "twilio_rejected" : "sip_rejected" });
        }
        catch (HttpRequestException exception)
        {
            _logger.LogWarning(exception, "Twilio was unreachable for a transfer.");
            return serviceResponse.Update(
                "Twilio was unreachable.",
                200,
                new VoiceTransferStartDto { Code = destinationType == Phone ? "twilio_rejected" : "sip_rejected" });
        }
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<bool>> DeleteTransferAsync(
        DeleteVoiceTransferDto deleteVoiceTransferDto,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to cancel transfer.", 500);

        if (!IsWorkerRequestForConversation(deleteVoiceTransferDto.ConversationId, roomName: null))
            return serviceResponse.Update("This worker credential is not bound to the conversation.", 403);

        var tenantId = _currentTenantService.CurrentTenantId;
        var agentTelephony = await LoadTelephonyConfigAsync(
            tenantId,
            deleteVoiceTransferDto.ConversationId,
            cancellationToken);
        var account = agentTelephony is null
            ? null
            : await ResolveTwilioAccountAsync(
                agentTelephony.Telephony.CredentialName,
                tenantId,
                cancellationToken);
        if (account is null)
            return serviceResponse.Update("Telephony is not configured.", 200, false);

        var leg = await _twilioVoiceClient.GetHumanLegAsync(
            account,
            deleteVoiceTransferDto.CallSid,
            cancellationToken);
        if (leg is null || !IsCancellableHumanLeg(leg, agentTelephony!))
            return serviceResponse.Update("Transfer was already ended.", 200, false);

        var cancelled = await _twilioVoiceClient.HangupAsync(
            account,
            deleteVoiceTransferDto.CallSid,
            cancellationToken);
        return serviceResponse.Update(
            cancelled ? "Transfer cancelled." : "Transfer was already ended.",
            200,
            cancelled);
    }

    /// <inheritdoc />
    public async Task<string?> GetTwilioAuthTokenAsync(
        Guid tenantId,
        string credentialName,
        CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(credentialName))
            return null;

        var account = await ResolveTwilioAccountAsync(credentialName, tenantId, cancellationToken);
        return account?.AuthToken;
    }

    /// <inheritdoc />
    public string BuildBriefingTwiML(VoiceTelephonyToken telephonyToken, string transferToken)
    {
        var actionUrl = $"{_environmentConfig.VoiceTelephonyPublicBaseUrl.TrimEnd('/')}/assist/voice/telephony/accept/{transferToken}";
        var briefing = SecurityElement.Escape(telephonyToken.Briefing) ?? string.Empty;

        return $"""
            <Response>
              <Say voice="alice">{briefing} Press 1 to connect the caller. Press 2 to decline.</Say>
              <Gather input="dtmf" numDigits="1" timeout="15" action="{SecurityElement.Escape(actionUrl)}" method="POST">
                <Say voice="alice">Press 1 to connect the caller. Press 2 to decline.</Say>
              </Gather>
              <Say voice="alice">We did not receive a response. The caller will be handled by the assistant.</Say>
              <Hangup/>
            </Response>
            """;
    }

    /// <inheritdoc />
    public string BuildAcceptTwiML(VoiceTelephonyToken telephonyToken, string transferToken, string? digits)
    {
        if (digits?.Trim() != "1")
        {
            return """
                <Response>
                  <Say voice="alice">Transfer declined. The caller will be handled by the assistant.</Say>
                  <Hangup/>
                </Response>
                """;
        }

        var streamUrl = BuildStreamUrl();
        return $"""
            <Response>
              <Say voice="alice">Connecting.</Say>
              <Connect>
                <Stream url="{SecurityElement.Escape(streamUrl)}">
                  <Parameter name="token" value="{SecurityElement.Escape(transferToken)}"/>
                </Stream>
              </Connect>
            </Response>
            """;
    }

    private sealed record VoiceAgentTelephony(
        VoiceTelephonyConfig Telephony,
        VoiceEscalationConfig Escalation);

    private async Task<VoiceAgentTelephony?> LoadTelephonyConfigAsync(
        Guid tenantId,
        Guid conversationId,
        CancellationToken cancellationToken)
    {
        if (tenantId == Guid.Empty || conversationId == Guid.Empty)
            return null;

        var flowVersionId = await _unitOfWork.ConversationRepo
            .GetByConditionAsync(existing =>
                existing.Id == conversationId &&
                existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => existing.FlowVersionId)
            .FirstOrDefaultAsync(cancellationToken);

        if (flowVersionId is null)
            return null;

        var reactFlowObject = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(existing =>
                existing.Id == flowVersionId.Value &&
                existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => existing.ReactFlowObject)
            .FirstOrDefaultAsync(cancellationToken);

        if (reactFlowObject is null)
            return null;

        var nodeConfig = VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(
            VoiceAgentGraphHelpers.TryParseFlow(reactFlowObject));
        return nodeConfig is null
            ? null
            : new VoiceAgentTelephony(
                VoiceTelephonyConfig.Read(nodeConfig),
                VoiceEscalationRules.Read(nodeConfig));
    }

    // IMPORTANT NOTE: the worker only forwards a destination it read from the resolved
    // settings, so anything else is a compromised or stale worker and never dialed.
    private static bool IsConfiguredDestination(
        VoiceEscalationConfig? escalation,
        string destinationType,
        string destination,
        VoiceTelephonyConfig? telephony)
    {
        if (escalation is null)
            return false;

        foreach (var rule in escalation.Rules)
        {
            if (DestinationMatches(rule.Destination, destinationType, destination, telephony))
                return true;

            if (rule.FallbackDestination is not null &&
                DestinationMatches(rule.FallbackDestination, destinationType, destination, telephony))
                return true;
        }

        return false;
    }

    private static bool DestinationMatches(
        VoiceEscalationDestinationConfig configured,
        string destinationType,
        string destination,
        VoiceTelephonyConfig? telephony)
    {
        if (string.Equals(configured.Type, destinationType, StringComparison.OrdinalIgnoreCase) is false)
            return false;

        if (destinationType == Phone)
            return string.Equals(configured.Number?.Trim(), destination, StringComparison.Ordinal);

        var domain = string.IsNullOrWhiteSpace(configured.SipDomain)
            ? telephony?.SipDomain
            : configured.SipDomain;
        return SipDestinationHelper.TryComposeCallTo(
                configured.SipTargetType,
                configured.SipTargetValue,
                domain,
                out var callTo,
                out _) &&
            string.Equals(callTo, destination, StringComparison.OrdinalIgnoreCase);
    }

    // IMPORTANT NOTE: the worker only sends a CallSid it read from this conversation's
    // transfer response. The leg's own numbers are checked against the conversation's
    // resolved rules and caller ID, so a stale or foreign SID is never hung up.
    private static bool IsCancellableHumanLeg(
        TwilioHumanLegDetail leg,
        VoiceAgentTelephony agentTelephony)
    {
        if (!string.Equals(leg.Status, "queued", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(leg.Status, "ringing", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(leg.Status, "in-progress", StringComparison.OrdinalIgnoreCase))
            return false;

        var destinationType = leg.To.StartsWith("sip:", StringComparison.OrdinalIgnoreCase) ? Sip : Phone;
        if (!IsConfiguredDestination(
                agentTelephony.Escalation,
                destinationType,
                leg.To,
                agentTelephony.Telephony))
            return false;

        var expectedFrom = destinationType == Phone
            ? agentTelephony.Telephony.CallerIdNumber
            : agentTelephony.Telephony.SipFromNumber;
        return string.Equals(leg.From, expectedFrom, StringComparison.Ordinal);
    }

    private async Task<TwilioAccount?> ResolveTwilioAccountAsync(
        string? credentialName,
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(credentialName))
            return null;

        // IMPORTANT NOTE: IgnoreQueryFilters below also drops the space filter, so the
        // query restates it and prefers the caller's space over a tenant-wide credential.
        var requestSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;
        var candidates = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(existing =>
                existing.Name == credentialName &&
                existing.TenantId == tenantId &&
                !existing.IsDisabled &&
                (existing.Scope == VaultCredentialScopeEnum.Tenant ||
                    (existing.Scope == VaultCredentialScopeEnum.Space && existing.SpaceId == requestSpaceId)))
            .Include(existing => existing.EncryptedKeyValues)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .ToListAsync(cancellationToken);

        var vaultCredential = candidates
            .OrderBy(existing => existing.Scope == VaultCredentialScopeEnum.Tenant ? 1 : 0)
            .ThenBy(existing => existing.CreatedOn)
            .FirstOrDefault();

        if (vaultCredential?.EncryptedKeyValues is null)
        {
            _logger.LogWarning("Telephony credential could not be resolved.");
            return null;
        }

        var data = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var keyValue in vaultCredential.EncryptedKeyValues)
        {
            try
            {
                data[keyValue.Name] = _stringEncryptionService.DecryptString(keyValue.Value);
            }
            catch (Exception exception)
            {
                _logger.LogWarning(exception, "Telephony credential value could not be decrypted.");
                return null;
            }
        }

        if (!data.TryGetValue("AccountSid", out var accountSid) ||
            !data.TryGetValue("AuthToken", out var authToken) ||
            string.IsNullOrWhiteSpace(accountSid) ||
            string.IsNullOrWhiteSpace(authToken))
        {
            _logger.LogWarning("Telephony credential is missing AccountSid or AuthToken.");
            return null;
        }

        return new TwilioAccount(accountSid, authToken);
    }

    private bool IsWorkerRequestForConversation(Guid conversationId, string? roomName)
    {
        if (_scope != WorkerScope || _conversationIdClaim != conversationId)
            return false;

        if (string.IsNullOrWhiteSpace(roomName))
            return true;

        return !string.IsNullOrWhiteSpace(_roomNameClaim) &&
            string.Equals(_roomNameClaim, roomName.Trim(), StringComparison.Ordinal);
    }

    private static bool IsSipUri(string value) =>
        Uri.TryCreate(value, UriKind.Absolute, out var uri) &&
        (uri.Scheme == "sip" || uri.Scheme == "sips");

    private static string TrimBriefing(string? briefing)
    {
        var value = briefing?.Trim() ?? string.Empty;
        return value.Length <= 300 ? value : value[..300];
    }

    private string BuildStreamUrl()
    {
        var configuredUrl = _environmentConfig.VoiceTelephonyStreamUrl?.Trim();
        if (!string.IsNullOrWhiteSpace(configuredUrl))
            return configuredUrl;

        var host = _environmentConfig.AppBaseUrl.Trim().TrimEnd('/');
        var httpsBase = host.StartsWith("http", StringComparison.OrdinalIgnoreCase)
            ? host
            : $"https://{host}";
        var wssBase = httpsBase.StartsWith("https://", StringComparison.OrdinalIgnoreCase)
            ? $"wss://{httpsBase["https://".Length..]}"
            : $"ws://{httpsBase["http://".Length..]}";
        return $"{wssBase}/llmpipeline/api/v2/voice/telephony/stream";
    }
}
