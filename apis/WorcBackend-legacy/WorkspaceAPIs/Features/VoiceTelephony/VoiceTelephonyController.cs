using WorkspaceAPIs.Features.VoiceTelephony.DTOs;
using WorkspaceAPIs.Features.VoiceTelephony.Service;

namespace WorkspaceAPIs.Features.VoiceTelephony;

[Route("assist/voice/telephony")]
[ApiController]
[Authorize]
public class VoiceTelephonyController : BaseApiController
{
    private readonly IVoiceTelephonyService _voiceTelephonyService;

    public VoiceTelephonyController(IVoiceTelephonyService voiceTelephonyService)
    {
        _voiceTelephonyService = voiceTelephonyService;
    }

    /// <summary>
    /// Retrieves the tenant-wide Twilio telephony setting.
    /// </summary>
    [HttpGet("settings")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<TenantTelephonySettingDto?>>> GetTenantTelephonySetting()
    {
        return ResultHelper(await _voiceTelephonyService.GetTenantTelephonySettingAsync(
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Updates the tenant-wide Twilio telephony setting.
    /// </summary>
    [HttpPut("settings")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<TenantTelephonySettingDto>>> UpdateTenantTelephonySetting(
        [FromBody] UpdateTenantTelephonySettingDto updateTenantTelephonySettingDto)
    {
        return ResultHelper(await _voiceTelephonyService.UpdateTenantTelephonySettingAsync(
            updateTenantTelephonySettingDto,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Retrieves list of phone numbers.
    /// </summary>
    [HttpGet("numbers")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<List<TelephonyPhoneNumberDto>>>> GetTelephonyPhoneNumbers()
    {
        return ResultHelper(await _voiceTelephonyService.GetTelephonyPhoneNumbersAsync(
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Retrieves a phone number by its ID.
    /// </summary>
    [HttpGet("numbers/{id:guid}")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<TelephonyPhoneNumberDto>>> GetTelephonyPhoneNumber(Guid id)
    {
        return ResultHelper(await _voiceTelephonyService.GetTelephonyPhoneNumberAsync(
            id,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Inserts a new phone number.
    /// </summary>
    [HttpPost("numbers")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<TelephonyPhoneNumberDto>>> InsertTelephonyPhoneNumber(
        [FromBody] InsertTelephonyPhoneNumberDto insertTelephonyPhoneNumberDto)
    {
        return ResultHelper(await _voiceTelephonyService.InsertTelephonyPhoneNumberAsync(
            insertTelephonyPhoneNumberDto,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Updates an existing phone number.
    /// </summary>
    [HttpPut("numbers")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<TelephonyPhoneNumberDto>>> UpdateTelephonyPhoneNumber(
        [FromBody] UpdateTelephonyPhoneNumberDto updateTelephonyPhoneNumberDto)
    {
        return ResultHelper(await _voiceTelephonyService.UpdateTelephonyPhoneNumberAsync(
            updateTelephonyPhoneNumberDto,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Deletes an existing phone number.
    /// </summary>
    [HttpDelete("numbers/{id:guid}")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteTelephonyPhoneNumber(Guid id)
    {
        return ResultHelper(await _voiceTelephonyService.DeleteTelephonyPhoneNumberAsync(
            id,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Applies the inbound voice webhook to a mapped Twilio number.
    /// </summary>
    [HttpPost("numbers/{id:guid}/connect")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<TelephonyPhoneNumberDto>>> ConnectTelephonyPhoneNumber(Guid id)
    {
        return ResultHelper(await _voiceTelephonyService.ConnectTelephonyPhoneNumberAsync(
            id,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Starts one outbound call that runs a published VoiceAgent.
    /// </summary>
    [HttpPost("calls")]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<PhoneCallStartDto>>> InsertPhoneCall(
        [FromBody] InsertPhoneCallDto insertPhoneCallDto)
    {
        return ResultHelper(await _voiceTelephonyService.InsertPhoneCallAsync(
            insertPhoneCallDto,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Starts one escalation leg for the worker's conversation.
    /// </summary>
    [HttpPost("transfer")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<VoiceTransferStartDto>>> InsertTransfer(
        [FromBody] InsertVoiceTransferDto insertVoiceTransferDto)
    {
        return ResultHelper(await _voiceTelephonyService.InsertTransferAsync(
            insertVoiceTransferDto,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Cancels the in-flight escalation human leg.
    /// </summary>
    [HttpPost("transfer/cancel")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteTransfer(
        [FromBody] DeleteVoiceTransferDto deleteVoiceTransferDto)
    {
        return ResultHelper(await _voiceTelephonyService.DeleteTransferAsync(
            deleteVoiceTransferDto,
            HttpContext.RequestAborted));
    }
}
