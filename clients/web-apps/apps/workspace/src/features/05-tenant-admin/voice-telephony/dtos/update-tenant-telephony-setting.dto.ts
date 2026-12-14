/**
 * Request to update the tenant-wide Twilio telephony values.
 */
export interface UpdateTenantTelephonySettingDto {
  /** The Twilio vault credential name holding the Account SID and Auth Token. */
  twilioCredentialName: string;

  /** The E.164 caller ID presented on phone calls. Max 20. */
  callerIdNumber: string;

  /** The default Twilio SIP domain for SIP escalation. Max 200. */
  sipDomain: string;

  /** The E.164 number presented as From on SIP calls. Max 20. */
  sipFromNumber: string;
}
