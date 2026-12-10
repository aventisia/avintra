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
    /// Starts one escalation leg for the worker's conversation.
    /// </summary>
    [HttpPost("transfer")]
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
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteTransfer(
        [FromBody] DeleteVoiceTransferDto deleteVoiceTransferDto)
    {
        return ResultHelper(await _voiceTelephonyService.DeleteTransferAsync(
            deleteVoiceTransferDto,
            HttpContext.RequestAborted));
    }
}
