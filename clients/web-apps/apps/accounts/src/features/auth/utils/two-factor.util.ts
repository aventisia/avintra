import type { TwoFactorChallengeDto, UserSessionDto } from "@avplatform/ui/dtos";
import { TwoFactorMethodEnum } from "@avplatform/ui/enums";

type TwoFactorMethod = "email" | "authenticator";

const toTwoFactorMethod = (method: TwoFactorMethodEnum | null | undefined): TwoFactorMethod =>
  method === TwoFactorMethodEnum.Authenticator ? "authenticator" : "email";

const isTwoFactorChallenge = (
  data: UserSessionDto | TwoFactorChallengeDto,
): data is TwoFactorChallengeDto => "challengeId" in data && "method" in data;

export { isTwoFactorChallenge, toTwoFactorMethod, type TwoFactorMethod };
