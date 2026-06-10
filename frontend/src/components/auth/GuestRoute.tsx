import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { AuthLoadingScreen } from "./AuthLoadingScreen";

/** Auth pages — redirect to app when already signed in. */
export function GuestRoute() {
  const { authEnabled, loading, session } = useAuth();

  if (!authEnabled) {
    return <Navigate to="/" replace />;
  }

  if (loading) {
    return <AuthLoadingScreen />;
  }

  if (session) {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
}
