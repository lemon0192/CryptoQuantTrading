import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ChartSurveillancePage } from "./pages/situation/ChartSurveillancePage";
import { ExecutiveBriefPage } from "./pages/situation/ExecutiveBriefPage";
import { IntelVerificationPage } from "./pages/situation/IntelVerificationPage";
import { ScenarioCommandPage } from "./pages/situation/ScenarioCommandPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 5000,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Layout />}>
            <Route index element={<ExecutiveBriefPage />} />
            <Route path="surveillance" element={<ChartSurveillancePage />} />
            <Route path="intelligence" element={<IntelVerificationPage />} />
            <Route path="scenarios" element={<ScenarioCommandPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
