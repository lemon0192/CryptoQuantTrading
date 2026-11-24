import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { BacktestPage } from "./pages/BacktestPage";
import { BlindReplayPage } from "./pages/BlindReplayPage";
import { ChartsPage } from "./pages/ChartsPage";
import { DataCatalogPage } from "./pages/DataCatalogPage";
import { MacroCockpitPage } from "./pages/MacroCockpitPage";
import { PaperRiskPage } from "./pages/PaperRiskPage";
import { ResearchPage } from "./pages/ResearchPage";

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
            <Route index element={<Navigate to="/catalog" replace />} />
            <Route path="catalog" element={<DataCatalogPage />} />
            <Route path="backtest" element={<BacktestPage />} />
            <Route path="charts" element={<ChartsPage />} />
            <Route path="research" element={<ResearchPage />} />
            <Route path="blind" element={<BlindReplayPage />} />
            <Route path="paper" element={<PaperRiskPage />} />
            <Route path="cockpit" element={<MacroCockpitPage />} />
            <Route path="*" element={<Navigate to="/catalog" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
