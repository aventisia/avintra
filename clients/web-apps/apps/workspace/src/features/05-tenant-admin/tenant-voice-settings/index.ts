export { getVoiceSettings, saveVoiceSettings } from "./apis/tenant-voice-settings.apis";
export { VoiceSettings } from "./components/VoiceSettings";
export { VOICE_SETTINGS_QUERY_KEY } from "./constants/tenant-voice-settings-query-key.constant";
export type {
  TenantDictationSettingsDto,
  TenantReadAloudSettingsDto,
  TenantVoiceSettingsDto,
  TenantVoiceSettingsUpdateDto,
} from "./dtos/tenant-voice-settings.dto";
