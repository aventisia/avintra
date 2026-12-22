using System.Security;
using Twilio.Exceptions;
using WorkspaceAPIs.Features.VoiceSessions.Service;
using WorkspaceAPIs.Features.VoiceTelephony.DTOs;

namespace WorkspaceAPIs.Features.VoiceTelephony.Service;

/// <summary>
/// Reads the VoiceAgent's Twilio telephony values and places or cancels the escalation human leg.
/// </summary>
public interface IVoiceTelephonyService
{
    /// <summary>Returns the tenant-wide Twilio telephony setting, or no data when unset.</summary>
    Task<ServiceResponse<TenantTelephonySettingDto?>> GetTenantTelephonySettingAsync(
        CancellationToken cancellationToken = default);

    /// <summary>Creates or updates the tenant-wide Twilio telephony setting.</summary>
    Task<ServiceResponse<TenantTelephonySettingDto>> UpdateTenantTelephonySettingAsync(
        UpdateTenantTelephonySettingDto updateTenantTelephonySettingDto,
        CancellationToken cancellationToken = default);

    /// <summary>Retrieves list of tenant phone numbers.</summary>
    Task<ServiceResponse<List<TelephonyPhoneNumberDto>>> GetTelephonyPhoneNumbersAsync(
        CancellationToken cancellationToken = default);

    /// <summary>Retrieves a tenant phone number by its ID.</summary>
    Task<ServiceResponse<TelephonyPhoneNumberDto>> GetTelephonyPhoneNumberAsync(
        Guid id,
        CancellationToken cancellationToken = default);

    /// <summary>Inserts a new tenant phone number mapping.</summary>
    Task<ServiceResponse<TelephonyPhoneNumberDto>> InsertTelephonyPhoneNumberAsync(
        InsertTelephonyPhoneNumberDto insertTelephonyPhoneNumberDto,
        CancellationToken cancellationToken = default);

    /// <summary>Updates an existing tenant phone number mapping.</summary>
    Task<ServiceResponse<TelephonyPhoneNumberDto>> UpdateTelephonyPhoneNumberAsync(
        UpdateTelephonyPhoneNumberDto updateTelephonyPhoneNumberDto,
        CancellationToken cancellationToken = default);

    /// <summary>Deletes an existing tenant phone number mapping.</summary>
    Task<ServiceResponse<bool>> DeleteTelephonyPhoneNumberAsync(
        Guid id,
        CancellationToken cancellationToken = default);

    /// <summary>Applies the inbound voice webhook to a mapped Twilio number.</summary>
    Task<ServiceResponse<TelephonyPhoneNumberDto>> ConnectTelephonyPhoneNumberAsync(
        Guid id,
        CancellationToken cancellationToken = default);

    /// <summary>Starts one outbound call that runs a published VoiceAgent.</summary>
    Task<ServiceResponse<PhoneCallStartDto>> InsertPhoneCallAsync(
        InsertPhoneCallDto insertPhoneCallDto,
        CancellationToken cancellationToken = default);

    /// <summary>Resolves the inbound route for a dialed Twilio number.</summary>
    Task<ServiceResponse<InboundPhoneNumberDto>> ResolveInboundPhoneNumberAsync(
        string phoneNumber,
        CancellationToken cancellationToken = default);

    /// <summary>Starts one inbound phone session for the mapped number or the selected menu option.</summary>
    Task<ServiceResponse<PhoneCallSessionDto>> StartInboundCallAsync(
        string phoneNumber,
        Guid? selectedFlowId,
        string? callerNumber,
        Guid expectedTenantId,
        CancellationToken cancellationToken = default);

    /// <summary>Starts one outbound phone session from the validated call binding.</summary>
    Task<ServiceResponse<PhoneCallSessionDto>> StartOutboundCallAsync(
        VoiceOutboundCallToken outboundCallToken,
        CancellationToken cancellationToken = default);

    /// <summary>Starts one escalation leg through Twilio for the worker's conversation.</summary>
    Task<ServiceResponse<VoiceTransferStartDto>> InsertTransferAsync(
        InsertVoiceTransferDto insertVoiceTransferDto,
        CancellationToken cancellationToken = default);

    /// <summary>Cancels the in-flight escalation human leg.</summary>
    Task<ServiceResponse<bool>> DeleteTransferAsync(
        DeleteVoiceTransferDto deleteVoiceTransferDto,
        CancellationToken cancellationToken = default);

    /// <summary>Returns the Twilio auth token from the tenant telephony setting, or null when unusable.</summary>
    Task<string?> GetTwilioAuthTokenAsync(
        Guid tenantId,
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
    private readonly IVoiceSessionService _voiceSessionService;
    private readonly IVoiceCallRateLimiter _rateLimiter;
    private readonly ILogger<VoiceTelephonyService> _logger;
    private readonly string _scope;
    private readonly Guid _conversationIdClaim;
    private readonly string _roomNameClaim;
    private readonly Guid _userId;

    /// <summary>Initializes the telephony service.</summary>
    public VoiceTelephonyService(
        IUnitOfWork unitOfWork,
        ICurrentTenantService currentTenantService,
        EnvironmentConfig environmentConfig,
        IStringEncryptionService stringEncryptionService,
        ITwilioVoiceClient twilioVoiceClient,
        IVoiceSessionService voiceSessionService,
        IVoiceCallRateLimiter rateLimiter,
        ILogger<VoiceTelephonyService> logger,
        IHttpContextAccessor httpContextAccessor)
    {
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _environmentConfig = environmentConfig;
        _stringEncryptionService = stringEncryptionService;
        _twilioVoiceClient = twilioVoiceClient;
        _voiceSessionService = voiceSessionService;
        _rateLimiter = rateLimiter;
        _logger = logger;

        var user = httpContextAccessor.HttpContext?.User;
        _scope = user?.FindFirstValue("scope") ?? string.Empty;
        _conversationIdClaim = Guid.TryParse(user?.FindFirstValue("conversation_id"), out var conversationId)
            ? conversationId
            : Guid.Empty;
        _roomNameClaim = user?.FindFirstValue("room_name")?.Trim() ?? string.Empty;
        _userId = Guid.TryParse(user?.FindFirstValue("uid"), out var userId)
            ? userId
            : Guid.Empty;
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<TenantTelephonySettingDto?>> GetTenantTelephonySettingAsync(
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<TenantTelephonySettingDto?>.Create(
            "Failed to retrieve telephony settings.",
            500);

        var tenantId = _currentTenantService.CurrentTenantId;
        if (tenantId == Guid.Empty)
            return serviceResponse.Update("Tenant was not resolved.", 400);

        var setting = await _unitOfWork.TenantTelephonySettingRepo
            .GetByConditionAsync(existing => existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .FirstOrDefaultAsync(cancellationToken);

        if (setting is null)
            return serviceResponse.Update("Telephony settings retrieved.", 200, null);

        var credential = await GetTwilioCredentialAsync(
            setting.TwilioCredentialId,
            tenantId,
            cancellationToken);
        return serviceResponse.Update("Telephony settings retrieved.", 200, new TenantTelephonySettingDto
        {
            TwilioCredentialId = setting.TwilioCredentialId,
            TwilioCredentialName = credential?.Name ?? string.Empty,
            CallerIdNumber = setting.CallerIdNumber,
            SipDomain = setting.SipDomain,
            SipFromNumber = setting.SipFromNumber,
        });
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<TenantTelephonySettingDto>> UpdateTenantTelephonySettingAsync(
        UpdateTenantTelephonySettingDto updateTenantTelephonySettingDto,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<TenantTelephonySettingDto>.Create(
            "Failed to update telephony settings.",
            500);

        var tenantId = _currentTenantService.CurrentTenantId;
        if (tenantId == Guid.Empty)
            return serviceResponse.Update("Tenant was not resolved.", 400);

        var credentialName = updateTenantTelephonySettingDto.TwilioCredentialName?.Trim() ?? string.Empty;
        var callerIdNumber = updateTenantTelephonySettingDto.CallerIdNumber?.Trim() ?? string.Empty;
        var sipDomain = updateTenantTelephonySettingDto.SipDomain?.Trim() ?? string.Empty;
        var sipFromNumber = updateTenantTelephonySettingDto.SipFromNumber?.Trim() ?? string.Empty;

        if (string.IsNullOrWhiteSpace(credentialName))
            return serviceResponse.Update("Twilio credential is required.", 422);
        if (callerIdNumber.Length > 0 && !SipDestinationHelper.IsE164(callerIdNumber))
            return serviceResponse.Update("Caller ID must be an E.164 phone number.", 422);
        if (sipDomain.Length > 0 && !SipDestinationHelper.IsValidDomain(sipDomain))
            return serviceResponse.Update("SIP domain must be a valid hostname.", 422);
        if (sipFromNumber.Length > 0 && !SipDestinationHelper.IsE164(sipFromNumber))
            return serviceResponse.Update("SIP from number must be an E.164 phone number.", 422);

        var credential = await GetTwilioCredentialByNameAsync(
            credentialName,
            tenantId,
            cancellationToken);
        if (credential is null)
            return serviceResponse.Update("Twilio credential was not found.", 422);
        if (ReadTwilioAccount(credential) is null)
            return serviceResponse.Update(
                "The Twilio credential must use Auth Token authentication and store the Account SID and Auth Token.",
                422);

        var setting = await _unitOfWork.TenantTelephonySettingRepo
            .GetByConditionAsync(existing => existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync(cancellationToken);

        if (setting is null)
        {
            setting = new TenantTelephonySetting
            {
                Id = Guid.NewGuid(),
                TenantId = tenantId,
                TwilioCredentialId = credential.Id,
                CallerIdNumber = callerIdNumber,
                SipDomain = sipDomain,
                SipFromNumber = sipFromNumber,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            };
            await _unitOfWork.TenantTelephonySettingRepo.InsertAsync(setting);
        }
        else
        {
            setting.TwilioCredentialId = credential.Id;
            setting.CallerIdNumber = callerIdNumber;
            setting.SipDomain = sipDomain;
            setting.SipFromNumber = sipFromNumber;
            setting.LastModifiedByUserId = _userId;
            setting.LastModifiedOn = DateTimeOffset.UtcNow;
            _unitOfWork.TenantTelephonySettingRepo.Update(setting);
        }

        try
        {
            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("Telephony settings were not saved.", 500);
        }
        catch (DbUpdateException)
        {
            return serviceResponse.Update("Telephony settings were already saved concurrently. Reload and try again.", 409);
        }

        return serviceResponse.Update("Telephony settings updated.", 200, new TenantTelephonySettingDto
        {
            TwilioCredentialId = setting.TwilioCredentialId,
            TwilioCredentialName = credential.Name,
            CallerIdNumber = setting.CallerIdNumber,
            SipDomain = setting.SipDomain,
            SipFromNumber = setting.SipFromNumber,
        });
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<List<TelephonyPhoneNumberDto>>> GetTelephonyPhoneNumbersAsync(
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<List<TelephonyPhoneNumberDto>>.Create(
            "Failed to retrieve phone numbers.",
            500);

        var tenantId = _currentTenantService.CurrentTenantId;
        if (tenantId == Guid.Empty)
            return serviceResponse.Update("Tenant was not resolved.", 400);

        var numbers = await _unitOfWork.TelephonyPhoneNumberRepo
            .GetByConditionAsync(existing => existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .OrderBy(existing => existing.PhoneNumber)
            .ToListAsync(cancellationToken);

        var numberIds = numbers.Select(number => number.Id).ToList();
        var options = numberIds.Count == 0
            ? []
            : await _unitOfWork.TelephonyMenuOptionRepo
                .GetByConditionAsync(option => numberIds.Contains(option.PhoneNumberId))
                .IgnoreQueryFilters()
                .AsNoTracking()
                .OrderBy(option => option.Digits)
                .ToListAsync(cancellationToken);
        var optionsByNumber = options
            .GroupBy(option => option.PhoneNumberId)
            .ToDictionary(group => group.Key, group => group.ToList());

        return serviceResponse.Update(
            "Phone numbers retrieved.",
            200,
            numbers
                .Select(number => MapPhoneNumber(number, optionsByNumber.GetValueOrDefault(number.Id)))
                .ToList());
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<TelephonyPhoneNumberDto>> GetTelephonyPhoneNumberAsync(
        Guid id,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<TelephonyPhoneNumberDto>.Create(
            "Failed to retrieve phone number.",
            500);

        var number = await GetTenantPhoneNumberAsync(id, tracked: false, cancellationToken);
        if (number is null)
            return serviceResponse.Update("Phone number not found.", 404);

        var options = await GetPhoneNumberOptionsAsync(number.Id, tracked: false, cancellationToken);
        return serviceResponse.Update("Phone number retrieved.", 200, MapPhoneNumber(number, options));
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<TelephonyPhoneNumberDto>> InsertTelephonyPhoneNumberAsync(
        InsertTelephonyPhoneNumberDto insertTelephonyPhoneNumberDto,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<TelephonyPhoneNumberDto>.Create(
            "Failed to insert phone number.",
            500);

        var tenantId = _currentTenantService.CurrentTenantId;
        if (tenantId == Guid.Empty)
            return serviceResponse.Update("Tenant was not resolved.", 400);

        var phoneNumber = NormalizePhoneNumber(insertTelephonyPhoneNumberDto.PhoneNumber);
        if (phoneNumber is null)
            return serviceResponse.Update("Phone number must be an E.164 number.", 422);

        var flowId = NormalizeFlowId(insertTelephonyPhoneNumberDto.FlowId);
        var menuOptions = NormalizeMenuOptions(insertTelephonyPhoneNumberDto.MenuOptions);
        var welcomeMessage = (insertTelephonyPhoneNumberDto.WelcomeMessage ?? string.Empty).Trim();
        if (welcomeMessage.Length > TelephonyMenuHelper.MaxWelcomeMessageLength)
            return serviceResponse.Update(
                $"Welcome message cannot exceed {TelephonyMenuHelper.MaxWelcomeMessageLength} characters.",
                422);
        var routingError = TelephonyMenuHelper.ValidateRouting(flowId, menuOptions);
        if (routingError is not null)
            return serviceResponse.Update(routingError, 422);
        if (flowId is not null)
            welcomeMessage = string.Empty;

        if (flowId is { } singleFlowId)
        {
            var (flowVersion, flowError) = await ResolvePublishedFlowVersionAsync(
                singleFlowId,
                tenantId,
                cancellationToken);
            if (flowVersion is null)
                return serviceResponse.Update(flowError!, 422);
        }
        else if (await FindUnavailableMenuOptionAsync(
                     menuOptions,
                     tenantId,
                     cancellationToken) is { } unavailableDigit)
        {
            return serviceResponse.Update(
                $"Menu option {unavailableDigit} is not a published voice agent.",
                422);
        }

        var account = await ResolveTenantTwilioAccountAsync(tenantId, cancellationToken);
        if (account is null)
            return serviceResponse.Update("Twilio telephony is not configured.", 422);

        var twilioNumber = await _twilioVoiceClient.GetPhoneNumberAsync(
            account,
            phoneNumber,
            cancellationToken);
        if (twilioNumber is null)
            return serviceResponse.Update("Phone number is not owned by the tenant's Twilio account.", 422);

        var duplicate = await _unitOfWork.TelephonyPhoneNumberRepo
            .GetByConditionAsync(existing => existing.PhoneNumber == phoneNumber)
            .IgnoreQueryFilters()
            .AnyAsync(cancellationToken);
        if (duplicate)
            return serviceResponse.Update("Phone number is already connected.", 409);

        var number = new TelephonyPhoneNumber
        {
            Id = Guid.NewGuid(),
            TenantId = tenantId,
            PhoneNumber = phoneNumber,
            FlowId = flowId,
            WelcomeMessage = welcomeMessage,
            CreatedByUserId = _userId,
            LastModifiedByUserId = _userId,
        };
        await _unitOfWork.TelephonyPhoneNumberRepo.InsertAsync(number);

        var optionEntities = menuOptions
            .Select(option => CreateMenuOption(number, option))
            .ToList();
        if (optionEntities.Count > 0)
            await _unitOfWork.TelephonyMenuOptionRepo.InsertAsync(optionEntities);

        try
        {
            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("Phone number was not saved.", 500);
        }
        catch (DbUpdateException)
        {
            return serviceResponse.Update("Phone number is already connected.", 409);
        }

        return serviceResponse.Update("Phone number inserted.", 201, MapPhoneNumber(number, optionEntities));
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<TelephonyPhoneNumberDto>> UpdateTelephonyPhoneNumberAsync(
        UpdateTelephonyPhoneNumberDto updateTelephonyPhoneNumberDto,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<TelephonyPhoneNumberDto>.Create(
            "Failed to update phone number.",
            500);

        var number = await GetTenantPhoneNumberAsync(
            updateTelephonyPhoneNumberDto.Id,
            tracked: true,
            cancellationToken);
        if (number is null)
            return serviceResponse.Update("Phone number not found.", 404);

        var tenantId = _currentTenantService.CurrentTenantId;
        var phoneNumber = NormalizePhoneNumber(updateTelephonyPhoneNumberDto.PhoneNumber);
        if (phoneNumber is null)
            return serviceResponse.Update("Phone number must be an E.164 number.", 422);

        var flowId = NormalizeFlowId(updateTelephonyPhoneNumberDto.FlowId);
        var menuOptions = NormalizeMenuOptions(updateTelephonyPhoneNumberDto.MenuOptions);
        var welcomeMessage = (updateTelephonyPhoneNumberDto.WelcomeMessage ?? string.Empty).Trim();
        if (welcomeMessage.Length > TelephonyMenuHelper.MaxWelcomeMessageLength)
            return serviceResponse.Update(
                $"Welcome message cannot exceed {TelephonyMenuHelper.MaxWelcomeMessageLength} characters.",
                422);
        var routingError = TelephonyMenuHelper.ValidateRouting(flowId, menuOptions);
        if (routingError is not null)
            return serviceResponse.Update(routingError, 422);
        if (flowId is not null)
            welcomeMessage = string.Empty;

        if (flowId is { } singleFlowId)
        {
            var (flowVersion, flowError) = await ResolvePublishedFlowVersionAsync(
                singleFlowId,
                tenantId,
                cancellationToken);
            if (flowVersion is null)
                return serviceResponse.Update(flowError!, 422);
        }
        else if (await FindUnavailableMenuOptionAsync(
                     menuOptions,
                     tenantId,
                     cancellationToken) is { } unavailableDigit)
        {
            return serviceResponse.Update(
                $"Menu option {unavailableDigit} is not a published voice agent.",
                422);
        }

        var numberChanged = !string.Equals(number.PhoneNumber, phoneNumber, StringComparison.Ordinal);
        if (numberChanged)
        {
            var account = await ResolveTenantTwilioAccountAsync(tenantId, cancellationToken);
            if (account is null)
                return serviceResponse.Update("Twilio telephony is not configured.", 422);

            var twilioNumber = await _twilioVoiceClient.GetPhoneNumberAsync(
                account,
                phoneNumber,
                cancellationToken);
            if (twilioNumber is null)
                return serviceResponse.Update("Phone number is not owned by the tenant's Twilio account.", 422);

            var duplicate = await _unitOfWork.TelephonyPhoneNumberRepo
                .GetByConditionAsync(existing =>
                    existing.PhoneNumber == phoneNumber &&
                    existing.Id != number.Id)
                .IgnoreQueryFilters()
                .AnyAsync(cancellationToken);
            if (duplicate)
                return serviceResponse.Update("Phone number is already connected.", 409);

            number.PhoneNumber = phoneNumber;
            number.VoiceUrlApplied = false;
        }

        var existingOptions = await GetPhoneNumberOptionsAsync(number.Id, tracked: true, cancellationToken);
        var savedOptions = await ApplyMenuOptionsAsync(number, existingOptions, menuOptions);

        number.FlowId = flowId;
        number.WelcomeMessage = welcomeMessage;
        number.LastModifiedByUserId = _userId;
        number.LastModifiedOn = DateTimeOffset.UtcNow;
        _unitOfWork.TelephonyPhoneNumberRepo.Update(number);

        try
        {
            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("Phone number was not saved.", 500);
        }
        catch (DbUpdateException)
        {
            return serviceResponse.Update("Phone number or menu option already exists. Reload and try again.", 409);
        }

        return serviceResponse.Update("Phone number updated.", 200, MapPhoneNumber(number, savedOptions));
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<bool>> DeleteTelephonyPhoneNumberAsync(
        Guid id,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete phone number.", 500);

        var number = await GetTenantPhoneNumberAsync(id, tracked: true, cancellationToken);
        if (number is null)
            return serviceResponse.Update("Phone number not found.", 404);

        // IMPORTANT NOTE: Twilio keeps its previous voice URL, so deleting a mapping never
        // silently restores a webhook that would call a deleted number record.
        _unitOfWork.TelephonyPhoneNumberRepo.Delete(number);

        var saved = await _unitOfWork.SaveAsync();
        return serviceResponse.Update(
            saved ? "Phone number deleted." : "Phone number was not deleted.",
            saved ? 200 : 500,
            saved);
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<TelephonyPhoneNumberDto>> ConnectTelephonyPhoneNumberAsync(
        Guid id,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<TelephonyPhoneNumberDto>.Create(
            "Failed to connect phone number.",
            500);

        var number = await GetTenantPhoneNumberAsync(id, tracked: true, cancellationToken);
        if (number is null)
            return serviceResponse.Update("Phone number not found.", 404);

        var account = await ResolveTenantTwilioAccountAsync(
            number.TenantId,
            cancellationToken);
        if (account is null)
            return serviceResponse.Update("Twilio telephony is not configured.", 422);

        var voiceUrl = BuildInboundVoiceUrl();
        if (!Uri.TryCreate(voiceUrl, UriKind.Absolute, out var voiceUri) ||
            (voiceUri.Scheme != Uri.UriSchemeHttp && voiceUri.Scheme != Uri.UriSchemeHttps))
            return serviceResponse.Update("The telephony public URL is not configured.", 500);

        var updated = await _twilioVoiceClient.SetIncomingNumberVoiceUrlAsync(
            account,
            number.PhoneNumber,
            voiceUrl,
            cancellationToken);
        if (!updated)
            return serviceResponse.Update("Twilio rejected the webhook update.", 502);

        number.VoiceUrlApplied = true;
        number.LastModifiedByUserId = _userId;
        number.LastModifiedOn = DateTimeOffset.UtcNow;
        _unitOfWork.TelephonyPhoneNumberRepo.Update(number);

        if (!await _unitOfWork.SaveAsync())
            return serviceResponse.Update("Phone number was not saved.", 500);

        var options = await GetPhoneNumberOptionsAsync(number.Id, tracked: false, cancellationToken);
        return serviceResponse.Update("Phone number connected.", 200, MapPhoneNumber(number, options));
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<PhoneCallStartDto>> InsertPhoneCallAsync(
        InsertPhoneCallDto insertPhoneCallDto,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<PhoneCallStartDto>.Create(
            "Failed to start phone call.",
            500);

        var tenantId = _currentTenantService.CurrentTenantId;
        if (tenantId == Guid.Empty)
            return serviceResponse.Update("Tenant was not resolved.", 400);
        if (_userId == Guid.Empty)
            return serviceResponse.Update("User was not resolved.", 401);

        var toNumber = NormalizePhoneNumber(insertPhoneCallDto.ToNumber);
        if (toNumber is null)
            return serviceResponse.Update("Phone number must be an E.164 number.", 422);
        if (SipDestinationHelper.IsPremiumRateNumber(toNumber))
            return serviceResponse.Update("Premium-rate numbers cannot be called.", 422);

        var (flowVersion, flowError) = await ResolvePublishedFlowVersionAsync(
            insertPhoneCallDto.FlowId,
            tenantId,
            cancellationToken);
        if (flowVersion is null)
            return serviceResponse.Update(flowError!, 422);

        var nodeConfig = VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(
            VoiceAgentGraphHelpers.TryParseFlow(flowVersion.ReactFlowObject));
        if (nodeConfig is null)
            return serviceResponse.Update("Voice agent configuration was not found.", 422);

        var variables = insertPhoneCallDto.Variables is null
            ? null
            : new Dictionary<string, string>(insertPhoneCallDto.Variables, StringComparer.Ordinal);
        if (VoiceAgentGraphHelpers.ValidateVariableOverrides(nodeConfig, variables) is string variableError)
            return serviceResponse.Update(variableError, 422);

        var account = await ResolveTenantTwilioAccountAsync(tenantId, cancellationToken);
        if (account is null)
            return serviceResponse.Update("Twilio telephony is not configured.", 422);

        var fromNumber = await ResolveOutboundFromNumberAsync(
            tenantId,
            flowVersion.FlowId,
            cancellationToken);
        if (fromNumber is null)
            return serviceResponse.Update(
                "No phone number is connected to this agent. Set the telephony caller ID.",
                422);

        var (outboundToken, _) = VoiceStreamTokenHelper.CreateOutboundCallToken(
            _environmentConfig,
            tenantId,
            flowVersion.FlowId,
            flowVersion.Id,
            _userId,
            variables);
        var answerUrl = $"{_environmentConfig.VoiceTelephonyPublicBaseUrl.TrimEnd('/')}/assist/voice/telephony/answer/{outboundToken}";
        if (!Uri.TryCreate(answerUrl, UriKind.Absolute, out var answerUri) ||
            (answerUri.Scheme != Uri.UriSchemeHttp && answerUri.Scheme != Uri.UriSchemeHttps))
            return serviceResponse.Update("The telephony public URL is not configured.", 500);

        if (!_rateLimiter.TryAcquire(
                $"phone-tenant:{tenantId}",
                _environmentConfig.VoicePhoneCallsPerTenantPerHour))
            return serviceResponse.Update("This organization has reached the phone call limit. Please try again later.", 429);
        if (!_rateLimiter.TryAcquire(
                $"phone-user:{_userId}",
                _environmentConfig.VoicePhoneCallsPerUserPerHour))
        {
            _rateLimiter.Release($"phone-tenant:{tenantId}");
            return serviceResponse.Update("You have reached the phone call limit. Please try again later.", 429);
        }

        try
        {
            var call = await _twilioVoiceClient.CreateOutboundCallAsync(
                account,
                toNumber,
                fromNumber,
                answerUrl,
                cancellationToken);
            return serviceResponse.Update(
                "Phone call started.",
                200,
                new PhoneCallStartDto { CallSid = call.CallSid });
        }
        catch (ApiException exception)
        {
            _rateLimiter.Release($"phone-user:{_userId}");
            _rateLimiter.Release($"phone-tenant:{tenantId}");
            _logger.LogWarning(
                "Twilio rejected an outbound phone call for tenant {TenantId}. status={Status}",
                tenantId,
                exception.Status);
            return serviceResponse.Update("Twilio rejected the call.", 502);
        }
        catch (HttpRequestException exception)
        {
            _rateLimiter.Release($"phone-user:{_userId}");
            _rateLimiter.Release($"phone-tenant:{tenantId}");
            _logger.LogWarning(exception, "Twilio was unreachable for an outbound phone call.");
            return serviceResponse.Update("Twilio was unreachable.", 502);
        }
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<InboundPhoneNumberDto>> ResolveInboundPhoneNumberAsync(
        string phoneNumber,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<InboundPhoneNumberDto>.Create(
            "Failed to resolve phone number.",
            500);

        var normalized = NormalizePhoneNumber(phoneNumber);
        if (normalized is null)
            return serviceResponse.Update("Phone number is invalid.", 400);

        var number = await _unitOfWork.TelephonyPhoneNumberRepo
            .GetByConditionAsync(existing => existing.PhoneNumber == normalized)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .FirstOrDefaultAsync(cancellationToken);
        if (number is null)
            return serviceResponse.Update("Phone number is not connected.", 404);

        var menuOptions = number.FlowId is null
            ? await ResolveAvailableMenuOptionsAsync(number, cancellationToken)
            : [];

        return serviceResponse.Update("Phone number resolved.", 200, new InboundPhoneNumberDto
        {
            TenantId = number.TenantId,
            FlowId = number.FlowId,
            WelcomeMessage = number.FlowId is null ? number.WelcomeMessage ?? string.Empty : string.Empty,
            MenuOptions = menuOptions,
        });
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<PhoneCallSessionDto>> StartInboundCallAsync(
        string phoneNumber,
        Guid? selectedFlowId,
        string? callerNumber,
        Guid expectedTenantId,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<PhoneCallSessionDto>.Create(
            "Failed to start inbound call.",
            500);

        var normalized = NormalizePhoneNumber(phoneNumber);
        if (normalized is null)
            return serviceResponse.Update("Phone number is invalid.", 400);

        var number = await _unitOfWork.TelephonyPhoneNumberRepo
            .GetByConditionAsync(existing => existing.PhoneNumber == normalized)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .FirstOrDefaultAsync(cancellationToken);
        if (number is null)
            return serviceResponse.Update("Phone number is not connected.", 404);

        // IMPORTANT NOTE: the webhook verified the Twilio signature for the tenant it resolved a
        // moment earlier. Fail closed when the mapping moved between the two reads.
        if (expectedTenantId == Guid.Empty || number.TenantId != expectedTenantId)
            return serviceResponse.Update("Phone number routing changed. Please try again.", 409);

        Guid flowId;
        if (number.FlowId is { } mappedFlowId)
        {
            if (selectedFlowId is not null)
                return serviceResponse.Update("This phone number is connected to one agent.", 422);
            flowId = mappedFlowId;
        }
        else
        {
            if (selectedFlowId is not { } selected || selected == Guid.Empty)
                return serviceResponse.Update("Select a menu option to start this call.", 422);

            var isConfiguredOption = await _unitOfWork.TelephonyMenuOptionRepo
                .GetByConditionAsync(option =>
                    option.PhoneNumberId == number.Id &&
                    option.TenantId == number.TenantId &&
                    option.FlowId == selected)
                .IgnoreQueryFilters()
                .AsNoTracking()
                .AnyAsync(cancellationToken);
            if (!isConfiguredOption)
                return serviceResponse.Update("This option is not part of the phone number menu.", 422);
            flowId = selected;
        }

        var (flowVersion, flowError) = await ResolvePublishedFlowVersionAsync(
            flowId,
            number.TenantId,
            cancellationToken);
        if (flowVersion is null)
            return serviceResponse.Update(flowError!, 409);

        var callerKey = NormalizePhoneNumber(callerNumber) ?? $"unknown-{number.Id:N}";
        var callerPartition = $"phone-caller:{callerKey}";
        var tenantPartition = $"phone-tenant:{number.TenantId}";

        void ReleaseReservations()
        {
            _rateLimiter.Release(callerPartition);
            _rateLimiter.Release(tenantPartition);
        }

        if (!_rateLimiter.TryAcquire(
                callerPartition,
                _environmentConfig.VoicePhoneCallsPerUserPerHour))
            return serviceResponse.Update("This caller has reached the phone call limit. Please try again later.", 429);

        if (!_rateLimiter.TryAcquire(
                tenantPartition,
                _environmentConfig.VoicePhoneCallsPerTenantPerHour))
        {
            _rateLimiter.Release(callerPartition);
            return serviceResponse.Update("This organization has reached the phone call limit. Please try again later.", 429);
        }

        var ownerUserId = await ResolveChannelOwnerUserIdAsync(
            number.TenantId,
            flowId,
            number.CreatedByUserId,
            cancellationToken);
        if (ownerUserId == Guid.Empty)
        {
            ReleaseReservations();
            return serviceResponse.Update("No workspace user can own this call.", 409);
        }

        var session = await _voiceSessionService.CreateChannelSessionAsync(
            number.TenantId,
            ownerUserId,
            flowVersion.Id,
            variables: null,
            ConversationVoiceSourceEnum.PhoneInbound,
            cancellationToken);
        if (session.Data is null || session.StatusCode != 200)
        {
            ReleaseReservations();
            return serviceResponse.Update(session.Message, session.StatusCode);
        }

        var conversationId = Guid.TryParse(session.Data.ConversationId, out var parsedConversationId)
            ? parsedConversationId
            : Guid.Empty;
        return serviceResponse.Update("Inbound call started.", 200, new PhoneCallSessionDto
        {
            ConversationId = conversationId,
            RoomName = session.Data.RoomName,
            CallerIdentity = BuildChannelCallerIdentity(ownerUserId),
        });
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<PhoneCallSessionDto>> StartOutboundCallAsync(
        VoiceOutboundCallToken outboundCallToken,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<PhoneCallSessionDto>.Create(
            "Failed to start outbound call.",
            500);

        var (flowVersion, flowError) = await ResolvePublishedFlowVersionAsync(
            outboundCallToken.FlowId,
            outboundCallToken.TenantId,
            cancellationToken);
        if (flowVersion is null)
            return serviceResponse.Update(flowError!, 409);
        if (flowVersion.Id != outboundCallToken.FlowVersionId)
            return serviceResponse.Update("A newer version of this voice agent is published.", 409);

        var variables = outboundCallToken.Variables.Count == 0
            ? null
            : outboundCallToken.Variables;

        var session = await _voiceSessionService.CreateChannelSessionAsync(
            outboundCallToken.TenantId,
            outboundCallToken.OwnerUserId,
            outboundCallToken.FlowVersionId,
            variables,
            ConversationVoiceSourceEnum.PhoneOutbound,
            cancellationToken);
        if (session.Data is null || session.StatusCode != 200)
            return serviceResponse.Update(session.Message, session.StatusCode);

        var conversationId = Guid.TryParse(session.Data.ConversationId, out var parsedConversationId)
            ? parsedConversationId
            : Guid.Empty;
        return serviceResponse.Update("Outbound call started.", 200, new PhoneCallSessionDto
        {
            ConversationId = conversationId,
            RoomName = session.Data.RoomName,
            CallerIdentity = BuildChannelCallerIdentity(outboundCallToken.OwnerUserId),
        });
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
        var escalation = await LoadEscalationConfigAsync(
            tenantId,
            insertVoiceTransferDto.ConversationId,
            cancellationToken);
        var telephony = await ResolveTelephonyAsync(tenantId, cancellationToken);

        if (!IsConfiguredDestination(escalation, destinationType, destination, telephony))
            return serviceResponse.Update(
                "Destination is not part of the agent's escalation rules.",
                200,
                destinationMissing);

        var configErrorCode = destinationType == Phone ? "telephony_not_configured" : "sip_not_configured";
        var destinationTypeLabel = destinationType == Phone ? Phone : Sip;
        var fromNumber = destinationType == Phone
            ? telephony?.CallerIdNumber ?? string.Empty
            : telephony?.SipFromNumber ?? string.Empty;

        if (telephony is null || telephony.CredentialId == Guid.Empty || !SipDestinationHelper.IsE164(fromNumber))
            return serviceResponse.Update(
                destinationType == Phone ? "Phone telephony is not configured." : "SIP telephony is not configured.",
                200,
                new VoiceTransferStartDto { Code = configErrorCode });

        var account = await ResolveTwilioAccountAsync(telephony.CredentialId, tenantId, cancellationToken);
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
                destinationTypeLabel,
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
        var escalation = await LoadEscalationConfigAsync(
            tenantId,
            deleteVoiceTransferDto.ConversationId,
            cancellationToken);
        var telephony = await ResolveTelephonyAsync(tenantId, cancellationToken);
        var account = telephony is null
            ? null
            : await ResolveTwilioAccountAsync(
                telephony.CredentialId,
                tenantId,
                cancellationToken);
        if (account is null)
            return serviceResponse.Update("Telephony is not configured.", 200, false);

        var leg = await _twilioVoiceClient.GetHumanLegAsync(
            account,
            deleteVoiceTransferDto.CallSid,
            cancellationToken);
        if (leg is null || !IsCancellableHumanLeg(leg, escalation, telephony))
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
        CancellationToken cancellationToken = default)
    {
        if (tenantId == Guid.Empty)
            return null;

        var setting = await _unitOfWork.TenantTelephonySettingRepo
            .GetByConditionAsync(existing => existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .FirstOrDefaultAsync(cancellationToken);
        if (setting is null)
            return null;

        var account = await ResolveTwilioAccountAsync(
            setting.TwilioCredentialId,
            tenantId,
            cancellationToken);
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

        var streamUrl = VoiceTelephonyUrls.BuildMediaStreamUrl(_environmentConfig);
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

    private async Task<TelephonyPhoneNumber?> GetTenantPhoneNumberAsync(
        Guid id,
        bool tracked,
        CancellationToken cancellationToken)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        if (id == Guid.Empty || tenantId == Guid.Empty)
            return null;

        var query = _unitOfWork.TelephonyPhoneNumberRepo
            .GetByConditionAsync(existing =>
                existing.Id == id &&
                existing.TenantId == tenantId)
            .IgnoreQueryFilters();
        return tracked
            ? await query.FirstOrDefaultAsync(cancellationToken)
            : await query.AsNoTracking().FirstOrDefaultAsync(cancellationToken);
    }

    private async Task<List<TelephonyMenuOption>> GetPhoneNumberOptionsAsync(
        Guid phoneNumberId,
        bool tracked,
        CancellationToken cancellationToken)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var query = _unitOfWork.TelephonyMenuOptionRepo
            .GetByConditionAsync(option =>
                option.PhoneNumberId == phoneNumberId &&
                (tenantId == Guid.Empty || option.TenantId == tenantId))
            .IgnoreQueryFilters();
        if (!tracked)
            query = query.AsNoTracking();

        return await query
            .OrderBy(option => option.Digits)
            .ToListAsync(cancellationToken);
    }

    private async Task<List<InboundMenuOptionDto>> ResolveAvailableMenuOptionsAsync(
        TelephonyPhoneNumber number,
        CancellationToken cancellationToken)
    {
        var options = await _unitOfWork.TelephonyMenuOptionRepo
            .GetByConditionAsync(option =>
                option.PhoneNumberId == number.Id &&
                option.TenantId == number.TenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .OrderBy(option => option.Digits)
            .ToListAsync(cancellationToken);
        if (options.Count == 0)
            return [];

        var flowIds = options.Select(option => option.FlowId).Distinct().ToList();
        var flowNames = await _unitOfWork.FlowRepo
            .GetByConditionAsync(existing =>
                flowIds.Contains(existing.Id) &&
                existing.TenantId == number.TenantId &&
                existing.Type == FlowTypesEnum.VoiceAgent)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => new { existing.Id, existing.Name })
            .ToDictionaryAsync(flow => flow.Id, flow => flow.Name, cancellationToken);

        var publishedFlowIds = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(existing =>
                flowIds.Contains(existing.FlowId) &&
                existing.TenantId == number.TenantId &&
                existing.IsPublished &&
                !existing.IsArchived)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => existing.FlowId)
            .Distinct()
            .ToListAsync(cancellationToken);
        var publishedFlowIdSet = publishedFlowIds.ToHashSet();

        return options
            .Where(option =>
                flowNames.ContainsKey(option.FlowId) &&
                publishedFlowIdSet.Contains(option.FlowId))
            .Select(option => new InboundMenuOptionDto
            {
                Digits = option.Digits,
                FlowId = option.FlowId,
                FlowName = flowNames[option.FlowId],
            })
            .ToList();
    }

    private async Task<string?> FindUnavailableMenuOptionAsync(
        IReadOnlyCollection<TelephonyMenuOptionDto> menuOptions,
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        foreach (var option in menuOptions)
        {
            var (flowVersion, _) = await ResolvePublishedFlowVersionAsync(
                option.FlowId,
                tenantId,
                cancellationToken);
            if (flowVersion is null)
                return option.Digits;
        }

        return null;
    }

    private async Task<List<TelephonyMenuOption>> ApplyMenuOptionsAsync(
        TelephonyPhoneNumber number,
        List<TelephonyMenuOption> existingOptions,
        IReadOnlyCollection<TelephonyMenuOptionDto> requestedOptions)
    {
        var requestedByDigits = requestedOptions
            .ToDictionary(option => option.Digits, StringComparer.Ordinal);

        var removed = existingOptions
            .Where(option => !requestedByDigits.ContainsKey(option.Digits))
            .ToList();
        if (removed.Count > 0)
            _unitOfWork.TelephonyMenuOptionRepo.Delete(removed);

        foreach (var option in existingOptions)
        {
            if (!requestedByDigits.TryGetValue(option.Digits, out var requested) ||
                option.FlowId == requested.FlowId)
                continue;

            option.FlowId = requested.FlowId;
            option.LastModifiedByUserId = _userId;
            option.LastModifiedOn = DateTimeOffset.UtcNow;
            _unitOfWork.TelephonyMenuOptionRepo.Update(option);
        }

        var existingDigits = existingOptions
            .Select(option => option.Digits)
            .ToHashSet(StringComparer.Ordinal);
        var added = requestedOptions
            .Where(option => !existingDigits.Contains(option.Digits))
            .Select(option => CreateMenuOption(number, option))
            .ToList();
        if (added.Count > 0)
            await _unitOfWork.TelephonyMenuOptionRepo.InsertAsync(added);

        return existingOptions
            .Where(option => requestedByDigits.ContainsKey(option.Digits))
            .Concat(added)
            .OrderBy(option => option.Digits, StringComparer.Ordinal)
            .ToList();
    }

    private TelephonyMenuOption CreateMenuOption(
        TelephonyPhoneNumber number,
        TelephonyMenuOptionDto option) =>
        new()
        {
            Id = Guid.NewGuid(),
            TenantId = number.TenantId,
            PhoneNumberId = number.Id,
            Digits = option.Digits,
            FlowId = option.FlowId,
            CreatedByUserId = _userId,
            LastModifiedByUserId = _userId,
        };

    private static Guid? NormalizeFlowId(Guid? flowId) =>
        flowId is { } value && value != Guid.Empty ? value : null;

    private static List<TelephonyMenuOptionDto> NormalizeMenuOptions(
        IEnumerable<TelephonyMenuOptionDto>? menuOptions) =>
        (menuOptions ?? [])
        .Select(option => new TelephonyMenuOptionDto
        {
            Digits = option.Digits?.Trim() ?? string.Empty,
            FlowId = option.FlowId,
        })
        .ToList();

    private async Task<(Entities.FlowVersion? Version, string? Error)> ResolvePublishedFlowVersionAsync(
        Guid flowId,
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        if (flowId == Guid.Empty || tenantId == Guid.Empty)
            return (null, "Voice agent was not found.");

        var flowExists = await _unitOfWork.FlowRepo
            .GetByConditionAsync(existing =>
                existing.Id == flowId &&
                existing.TenantId == tenantId &&
                existing.Type == FlowTypesEnum.VoiceAgent)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => existing.Id)
            .FirstOrDefaultAsync(cancellationToken);
        if (flowExists == Guid.Empty)
            return (null, "Voice agent was not found.");

        var version = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(existing =>
                existing.FlowId == flowId &&
                existing.TenantId == tenantId &&
                existing.IsPublished &&
                !existing.IsArchived)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .OrderByDescending(existing => existing.VersionNumber)
            .FirstOrDefaultAsync(cancellationToken);
        return version is null
            ? (null, "Voice agent has no published version.")
            : (version, null);
    }

    private async Task<TwilioAccount?> ResolveTenantTwilioAccountAsync(
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        var telephony = await ResolveTelephonyAsync(tenantId, cancellationToken);
        return telephony is null
            ? null
            : await ResolveTwilioAccountAsync(
                telephony.CredentialId,
                tenantId,
                cancellationToken);
    }

    private async Task<string?> ResolveOutboundFromNumberAsync(
        Guid tenantId,
        Guid flowId,
        CancellationToken cancellationToken)
    {
        var mapped = await _unitOfWork.TelephonyPhoneNumberRepo
            .GetByConditionAsync(existing =>
                existing.TenantId == tenantId &&
                existing.FlowId == flowId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .OrderBy(existing => existing.CreatedOn)
            .Select(existing => existing.PhoneNumber)
            .FirstOrDefaultAsync(cancellationToken);
        if (!string.IsNullOrWhiteSpace(mapped))
            return mapped;

        var callerId = await _unitOfWork.TenantTelephonySettingRepo
            .GetByConditionAsync(existing => existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => existing.CallerIdNumber)
            .FirstOrDefaultAsync(cancellationToken);
        var normalizedCallerId = NormalizePhoneNumber(callerId);
        return normalizedCallerId;
    }

    private async Task<Guid> ResolveChannelOwnerUserIdAsync(
        Guid tenantId,
        Guid flowId,
        Guid fallbackUserId,
        CancellationToken cancellationToken)
    {
        var flowOwner = await _unitOfWork.FlowRepo
            .GetByConditionAsync(existing => existing.Id == flowId && existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => existing.CreatedByUserId)
            .FirstOrDefaultAsync(cancellationToken);
        if (await WorkspaceUserExistsAsync(flowOwner, cancellationToken))
            return flowOwner;

        return await WorkspaceUserExistsAsync(fallbackUserId, cancellationToken)
            ? fallbackUserId
            : Guid.Empty;
    }

    private Task<bool> WorkspaceUserExistsAsync(Guid userId, CancellationToken cancellationToken) =>
        userId == Guid.Empty
            ? Task.FromResult(false)
            : _unitOfWork.WorkspaceUserRepo
                .GetByConditionAsync(existing => existing.Id == userId)
                .IgnoreQueryFilters()
                .AsNoTracking()
                .AnyAsync(cancellationToken);

    // IMPORTANT NOTE: the worker links RoomIO to `user-{ownerUserId}` for every session,
    // browser or phone, so a phone gateway that joined as anything else was never seen.
    internal static string BuildChannelCallerIdentity(Guid ownerUserId) =>
        ownerUserId == Guid.Empty ? "user" : $"user-{ownerUserId}";

    private string BuildInboundVoiceUrl() =>
        $"{_environmentConfig.VoiceTelephonyPublicBaseUrl.TrimEnd('/')}/assist/voice/telephony/inbound";

    private static string? NormalizePhoneNumber(string? value)
    {
        var number = value?.Trim() ?? string.Empty;
        return SipDestinationHelper.IsE164(number) ? number : null;
    }

    private static TelephonyPhoneNumberDto MapPhoneNumber(
        TelephonyPhoneNumber number,
        IEnumerable<TelephonyMenuOption>? menuOptions = null) =>
        new()
        {
            Id = number.Id,
            PhoneNumber = number.PhoneNumber,
            FlowId = number.FlowId,
            WelcomeMessage = number.WelcomeMessage ?? string.Empty,
            VoiceUrlApplied = number.VoiceUrlApplied,
            MenuOptions = (menuOptions ?? [])
                .OrderBy(option => option.Digits, StringComparer.Ordinal)
                .Select(option => new TelephonyMenuOptionDto
                {
                    Digits = option.Digits,
                    FlowId = option.FlowId,
                })
                .ToList(),
        };

    private async Task<VoiceEscalationConfig?> LoadEscalationConfigAsync(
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
        return nodeConfig is null ? null : VoiceEscalationRules.Read(nodeConfig);
    }

    // IMPORTANT NOTE: telephony is tenant configuration; a flow version never stores
    // credentials, caller IDs, or SIP domains.
    private async Task<VoiceTelephonyConfig?> ResolveTelephonyAsync(
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        if (tenantId == Guid.Empty)
            return null;

        var setting = await _unitOfWork.TenantTelephonySettingRepo
            .GetByConditionAsync(existing => existing.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .FirstOrDefaultAsync(cancellationToken);
        return setting is null ? null : VoiceTelephonyConfig.FromTenant(setting);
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
        VoiceEscalationConfig? escalation,
        VoiceTelephonyConfig? telephony)
    {
        if (telephony is null)
            return false;

        if (!string.Equals(leg.Status, "queued", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(leg.Status, "ringing", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(leg.Status, "in-progress", StringComparison.OrdinalIgnoreCase))
            return false;

        var destinationType = leg.To.StartsWith("sip:", StringComparison.OrdinalIgnoreCase) ? Sip : Phone;
        if (!IsConfiguredDestination(escalation, destinationType, leg.To, telephony))
            return false;

        var expectedFrom = destinationType == Phone
            ? telephony.CallerIdNumber
            : telephony.SipFromNumber;
        return string.Equals(leg.From, expectedFrom, StringComparison.Ordinal);
    }

    private IQueryable<VaultCredential> TwilioCredentialQuery(Guid tenantId) =>
        _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(existing =>
                existing.TenantId == tenantId &&
                existing.Type == VaultCredentialTypesEnum.Twilio &&
                !existing.IsDisabled)
            .Include(existing => existing.EncryptedKeyValues)
            .IgnoreQueryFilters()
            .AsNoTracking();

    private async Task<VaultCredential?> GetTwilioCredentialAsync(
        Guid credentialId,
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        if (credentialId == Guid.Empty || tenantId == Guid.Empty)
            return null;

        return await TwilioCredentialQuery(tenantId)
            .FirstOrDefaultAsync(existing => existing.Id == credentialId, cancellationToken);
    }

    private async Task<VaultCredential?> GetTwilioCredentialByNameAsync(
        string credentialName,
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(credentialName) || tenantId == Guid.Empty)
            return null;

        return await TwilioCredentialQuery(tenantId)
            .Where(existing =>
                existing.Name == credentialName &&
                (existing.EnvType == _currentTenantService.CurrentEnvType ||
                    existing.EnvType == ConfigureEnvironmentType.Any))
            .OrderBy(existing => existing.CreatedOn)
            .FirstOrDefaultAsync(cancellationToken);
    }

    private async Task<TwilioAccount?> ResolveTwilioAccountAsync(
        Guid credentialId,
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        var vaultCredential = await GetTwilioCredentialAsync(
            credentialId,
            tenantId,
            cancellationToken);
        if (vaultCredential is null)
        {
            _logger.LogWarning("Telephony credential could not be resolved.");
            return null;
        }

        return ReadTwilioAccount(vaultCredential);
    }

    private TwilioAccount? ReadTwilioAccount(VaultCredential vaultCredential)
    {
        var data = ReadVaultCredentialData(vaultCredential.Data);
        foreach (var keyValue in vaultCredential.EncryptedKeyValues ?? [])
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

        if (data.TryGetValue("AuthType", out var authType) &&
            !string.Equals(authType, nameof(AuthenticationType.AuthToken), StringComparison.Ordinal))
        {
            _logger.LogWarning("Telephony credential must use Auth Token authentication.");
            return null;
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

    private static Dictionary<string, string> ReadVaultCredentialData(string? data)
    {
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (string.IsNullOrWhiteSpace(data))
            return values;

        try
        {
            using var document = JsonDocument.Parse(data);
            if (document.RootElement.ValueKind != JsonValueKind.Object)
                return values;

            foreach (var property in document.RootElement.EnumerateObject())
            {
                if (property.Value.ValueKind == JsonValueKind.String)
                    values[property.Name] = property.Value.GetString() ?? string.Empty;
            }
        }
        catch (System.Text.Json.JsonException)
        {
        }

        return values;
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
}
