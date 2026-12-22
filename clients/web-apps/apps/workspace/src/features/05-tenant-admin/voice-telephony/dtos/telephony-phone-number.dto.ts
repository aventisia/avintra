/**
 * One DTMF option on a phone number that presents a voice agent menu.
 */
export interface TelephonyMenuOptionDto {
  /** The one-digit DTMF code. Max 1. */
  digits: string;

  /** The published VoiceAgent flow this option starts. */
  flowId: string;
}

/**
 * One tenant phone number that answers for one VoiceAgent flow or presents a menu.
 */
export interface TelephonyPhoneNumberDto {
  /** The phone number record ID. */
  id: string;

  /** The E.164 number Twilio dials. Max 20. */
  phoneNumber: string;

  /** The VoiceAgent flow this number answers for, or null when it presents a menu. */
  flowId: string | null;

  /** The greeting spoken before the menu options; empty for a single-agent number. Max 500. */
  welcomeMessage: string;

  /** Whether the inbound voice webhook is applied to the number. */
  voiceUrlApplied: boolean;

  /** The menu options ordered by digit; empty for a single-agent number. */
  menuOptions: TelephonyMenuOptionDto[];
}

/**
 * Request to add one tenant Twilio number for one VoiceAgent or a DTMF menu.
 */
export interface InsertTelephonyPhoneNumberDto {
  /** The E.164 number owned by the tenant's Twilio account. Max 20. */
  phoneNumber: string;

  /** The VoiceAgent flow this number answers for, or null to present a menu. */
  flowId: string | null;

  /** The greeting spoken before the menu options; empty for a single-agent number. Max 500. */
  welcomeMessage: string;

  /** The menu options; empty for a single-agent number. */
  menuOptions: TelephonyMenuOptionDto[];
}

/**
 * Request to update one tenant phone number mapping or menu.
 */
export interface UpdateTelephonyPhoneNumberDto {
  /** The phone number record ID. */
  id: string;

  /** The E.164 number owned by the tenant's Twilio account. Max 20. */
  phoneNumber: string;

  /** The VoiceAgent flow this number answers for, or null to present a menu. */
  flowId: string | null;

  /** The greeting spoken before the menu options; empty for a single-agent number. Max 500. */
  welcomeMessage: string;

  /** The menu options; empty for a single-agent number. */
  menuOptions: TelephonyMenuOptionDto[];
}
