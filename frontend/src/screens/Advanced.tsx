import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient, SystemOverview, SystemHealth, TokenDetail } from "../api/client";
import { OverviewView } from "../views/OverviewView";
import { DiscoveryView } from "../views/DiscoveryView";
import { AgentsView } from "../views/AgentsView";
import { DecisionsView } from "../views/DecisionsView";
import { ResearchView } from "../views/ResearchView";
import { ControlCentreView } from "../views/ControlCentreView";
import { TokenDetailModal } from "../views/TokenDetailModal";
import { Button } from "../components/ui";

const VIEWS = ["overview", "discovery", "agents", "decisions", "research", "controls"];

export const Advanced: React.FC = () => {
  const qc = useQueryClient();
  const [currentTab, setCurrentTab] = useState<string>("overview");
  const [selectedMint, setSelectedMint] = useState<string | null>(null);
  const [tokenModalOpen, setTokenModalOpen] = useState<boolean>(false);

  // Queries
  const { data: overview, isLoading: overviewLoading } = useQuery<SystemOverview>({
    queryKey: ["overview"],
    queryFn: () => apiClient.getOverview(),
  });

  const { data: discoveryTokens = [], isLoading: discoveryLoading, refetch: refetchDiscovery } = useQuery({
    queryKey: ["discovery"],
    queryFn: () => apiClient.getDiscoveryTokens({ limit: 100 }),
  });

  const { data: investigations = [], isLoading: agentsLoading, refetch: refetchAgents } = useQuery({
    queryKey: ["agents"],
    queryFn: () => apiClient.getAgentInvestigations({ limit: 50 }),
  });

  const { data: decisions = [], isLoading: decisionsLoading, refetch: refetchDecisions } = useQuery({
    queryKey: ["decisions"],
    queryFn: () => apiClient.getDecisions({ limit: 50 }),
  });

  const { data: performance, isLoading: researchLoading, refetch: refetchResearch } = useQuery({
    queryKey: ["research"],
    queryFn: () => apiClient.getResearchPerformance(),
  });

  const { data: health, isLoading: healthLoading, refetch: refetchHealth } = useQuery<SystemHealth>({
    queryKey: ["health"],
    queryFn: () => apiClient.getSystemHealth(),
  });

  const { data: tokenDetail } = useQuery<TokenDetail>({
    queryKey: ["token", selectedMint],
    queryFn: () => apiClient.getTokenDetail(selectedMint!),
    enabled: !!selectedMint && tokenModalOpen,
  });

  const handleSelectToken = (mint: string) => {
    setSelectedMint(mint);
    setTokenModalOpen(true);
  };

  const handleTriggerInvestigation = async (mint: string) => {
    try {
      await apiClient.triggerInvestigation(mint);
      qc.invalidateQueries({ queryKey: ["agents"] });
      qc.invalidateQueries({ queryKey: ["token", mint] });
    } catch (err) {
      console.error("Failed to trigger investigation:", err);
    }
  };

  const handleExecuteControl = async (cmd: {
    action: string;
    confirmation?: boolean;
    target_id?: string;
    parameters?: any;
    operator_notes?: string;
  }) => {
    const res = await apiClient.executeControl(cmd);
    qc.invalidateQueries({ queryKey: ["health"] });
    qc.invalidateQueries({ queryKey: ["overview"] });
    qc.invalidateQueries({ queryKey: ["positions"] });
    return res;
  };

  return (
    <div>
      <div className="flex flex-wrap gap-2 mb-4">
        {VIEWS.map((view) => (
          <Button key={view} tone={view === currentTab ? "primary" : "quiet"} className="capitalize" onClick={() => setCurrentTab(view)}>
            {view}
          </Button>
        ))}
      </div>

        {currentTab === "overview" && (
          <OverviewView
            overview={overview}
            isLoading={overviewLoading}
            onNavigate={(tab) => VIEWS.includes(tab) && setCurrentTab(tab)}
          />
        )}

        {currentTab === "discovery" && (
          <DiscoveryView
            tokens={discoveryTokens}
            isLoading={discoveryLoading}
            onSelectToken={handleSelectToken}
            onRefresh={() => refetchDiscovery()}
          />
        )}

        {currentTab === "agents" && (
          <AgentsView
            investigations={investigations}
            isLoading={agentsLoading}
            onRefresh={() => refetchAgents()}
            onSelectToken={handleSelectToken}
          />
        )}

        {currentTab === "decisions" && (
          <DecisionsView
            decisions={decisions}
            isLoading={decisionsLoading}
            onRefresh={() => refetchDecisions()}
            onSelectToken={handleSelectToken}
          />
        )}

        {currentTab === "research" && (
          <ResearchView
            performance={performance}
            isLoading={researchLoading}
            onRefresh={() => refetchResearch()}
          />
        )}

        {currentTab === "controls" && (
          <ControlCentreView
            health={health}
            isLoading={healthLoading}
            onRefresh={() => refetchHealth()}
            onExecuteControl={handleExecuteControl}
          />
        )}

      {/* Token Detail Modal */}
      <TokenDetailModal
        token={tokenDetail || null}
        isOpen={tokenModalOpen}
        onClose={() => {
          setTokenModalOpen(false);
          setSelectedMint(null);
        }}
        onTriggerInvestigation={handleTriggerInvestigation}
      />

    </div>
  );
};
