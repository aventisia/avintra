import { IS_TAURI } from "@avplatform/ui/constants";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useDesktopWindowClose } from "@/hooks/useDesktopWindowClose.hook";

const DESKTOP_WINDOW_PATHS = ["/desktop/sign-in", "/desktop/callback", "/redirect"];

/** In the desktop window only its sign-in screens render; everywhere else only a browser does. */
const DesktopRouteGuard = () => {
  const { pathname } = useLocation();
  useDesktopWindowClose();

  if (IS_TAURI) {
    return DESKTOP_WINDOW_PATHS.includes(pathname) ? (
      <Outlet />
    ) : (
      <Navigate to="/desktop/sign-in" replace />
    );
  }

  if (pathname === "/desktop/sign-in") return <Navigate to="/login" replace />;

  return <Outlet />;
};

export { DesktopRouteGuard };
