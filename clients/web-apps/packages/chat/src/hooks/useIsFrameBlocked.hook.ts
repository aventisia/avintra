import { useLayoutEffect, useState } from "react";

/** True once the page's security policy has blocked a frame. */
export const useIsFrameBlocked = () => {
  const [isBlocked, setIsBlocked] = useState(false);
  useLayoutEffect(() => {
    // IMPORTANT NOTE: the production frame-src policy blocks a frame without an error; the policy-violation event is the only signal.
    const onViolation = (event: SecurityPolicyViolationEvent) => {
      if (event.effectiveDirective === "frame-src" || event.effectiveDirective === "child-src")
        setIsBlocked(true);
    };
    document.addEventListener("securitypolicyviolation", onViolation);
    return () => document.removeEventListener("securitypolicyviolation", onViolation);
  }, []);
  return isBlocked;
};
