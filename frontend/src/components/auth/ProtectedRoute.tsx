import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { AuthLoadingScreen } from "./AuthLoadingScreen";

export function ProtectedRoute() {
  const { authEnabled, loading, session } = useAuth();
  const location = useLocation();

  if (!authEnabled) {
    return <Outlet />;
  }

  if (loading) {
    return <AuthLoadingScreen />;
  }

  if (!session) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
}
