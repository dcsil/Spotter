import "./App.css";
import { useAuth } from "./auth/AuthProvider";
import LoginPage from "./auth/LoginPage";
import Dashboard from "./components/Dashboard";

export default function App() {
  const { token, loading } = useAuth();

  if (loading) return <main className="app narrow">Loading…</main>;
  if (!token) return <LoginPage />;
  return <Dashboard token={token} />;
}
