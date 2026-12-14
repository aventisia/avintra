/**
 * Tenant-wide Twilio telephony values used by every VoiceAgent escalation and phone channel.
 */
export interface TenantTelephonySettingDto {
  /** The tenant vault credential of Twilio type holding the Account SID and Auth Token. */
  twilioCredentialId: string;

  /** The resolved credential name for display; ignored on update. */
  twilioCredentialName: string;

  /** The E.164 caller ID presented on phone calls. Max 20. */
  callerIdNumber: string;

  /** The default Twilio SIP domain for SIP escalation. Max 200. */
  sipDomain: string;

  /** The E.164 number presented as From on SIP calls. Max 20. */
  sipFromNumber: string;
}
