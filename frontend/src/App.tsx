import { OfflineStatus } from "./components/OfflineStatus";
import { useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { api, readStoredBdmCode, storeBdmCode } from "./api";
import type { BootstrapResponse } from "./types";
import { Layout } from "./components/Layout";
import { ErrorBlock, LoadingBlock } from "./components/States";
import { SelectBdmPage } from "./pages/SelectBdmPage";
import { TodayPage } from "./pages/TodayPage";
import { OutletBriefPage } from "./pages/OutletBriefPage";
import { FollowUpsPage } from "./pages/FollowUpsPage";
import { VisitDetailPage } from "./pages/VisitDetailPage";
import { ManagerPage } from "./pages/ManagerPage";
import { LabelsPage } from "./pages/LabelsPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { SimulatedShopkeeperPage } from "./pages/SimulatedShopkeeperPage";

export default function App() {
  const [bootstrap, setBootstrap] = useState<BootstrapResponse | null>(null);
  const [bootError, setBootError] = useState<unknown>(null);
  const [selectedCode, setSelectedCode] = useState<string | null>(() => readStoredBdmCode());
  const location = useLocation();

  const loadBootstrap = useCallback(async (signal?: AbortSignal) => {
    setBootError(null);
    try {
      const data = await api.bootstrap(signal);
      setBootstrap(data);
      setSelectedCode((current) => {
        if (current && !data.bdms.some((bdm) => bdm.bdm_code === current)) {
          storeBdmCode(null);
          return null;
        }
        return current;
      });
    } catch (error) {
      if ((error as { name?: string }).name === "AbortError") return;
      setBootError(error);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadBootstrap(controller.signal);
    return () => controller.abort();
  }, [loadBootstrap]);

  const selectBdm = useCallback((code: string) => {
    storeBdmCode(code);
    setSelectedCode(code);
  }, []);

  const refreshBootstrap = useCallback(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  if (bootError) {
    return (
      <div className="app-frame">
        <main className="app-main standalone-state">
          <ErrorBlock
            title="Could not load the demo dataset"
            error={bootError}
            onRetry={() => void loadBootstrap()}
          />
        </main>
      </div>
    );
  }

  if (!bootstrap) {
    return (
      <div className="app-frame">
        <main className="app-main standalone-state">
          <LoadingBlock label="Loading demo dataset…" />
        </main>
      </div>
    );
  }

  const selectedBdm = bootstrap.bdms.find((bdm) => bdm.bdm_code === selectedCode) ?? null;
  const requireBdm = (element: JSX.Element) =>
    selectedBdm ? element : <Navigate to="/select" replace state={{ from: location.pathname }} />;

  return (
    <Layout bootstrap={bootstrap} selectedBdm={selectedBdm}>
      {selectedBdm && <OfflineStatus key={selectedBdm.bdm_code} owner={selectedBdm.bdm_code} />}
      <Routes>
        <Route
          path="/select"
          element={
            <SelectBdmPage bootstrap={bootstrap} selectedCode={selectedCode} onSelect={selectBdm} />
          }
        />
        <Route path="/" element={<Navigate to={selectedBdm ? "/today" : "/select"} replace />} />
        <Route
          path="/today"
          element={requireBdm(<TodayPage bootstrap={bootstrap} bdm={selectedBdm!} />)}
        />
        <Route
          path="/outlets/:outletCode"
          element={
            requireBdm(
              <OutletBriefPage
                bootstrap={bootstrap}
                bdm={selectedBdm!}
                refreshBootstrap={refreshBootstrap}
              />,
            )
          }
        />
        <Route
          path="/follow-ups"
          element={requireBdm(<FollowUpsPage bootstrap={bootstrap} bdm={selectedBdm!} />)}
        />
        <Route path="/visits/:visitId" element={requireBdm(<VisitDetailPage />)} />
        <Route path="/labels" element={requireBdm(<LabelsPage bdm={selectedBdm!} />)} />
        <Route path="/simulated-shopkeeper" element={<SimulatedShopkeeperPage />} />
        <Route
          path="/manager"
          element={
            <ManagerPage
              bootstrap={bootstrap}
              selectedBdm={selectedBdm}
              refreshBootstrap={refreshBootstrap}
            />
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Layout>
  );
}
