import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { ErroDaTela } from "./components/Suporte";
import { Loading } from "./components/ui";
import { AccountPage } from "./features/account/AccountPage";
import { HomePage } from "./features/home/HomePage";
import { ConsumptionPage } from "./features/consumption/ConsumptionPage";
import { ConsumptionsPage } from "./features/consumption/ConsumptionsPage";
import { LoginPage } from "./features/auth/LoginPage";
import { ItemPage } from "./features/inventory/ItemPage";
import { SessionPage } from "./features/inventory/SessionPage";
import { SessionsPage } from "./features/inventory/SessionsPage";
import { ReceivingPage } from "./features/receiving/ReceivingPage";
import { ReceivingsPage } from "./features/receiving/ReceivingsPage";
import { LossPage } from "./features/losses/LossPage";
import { LossesPage } from "./features/losses/LossesPage";
import { ReturnPage } from "./features/returns/ReturnPage";
import { ReturnsPage } from "./features/returns/ReturnsPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { AutomacaoPage } from "./features/automacao/AutomacaoPage";
import { BancoFeriadosPage } from "./features/escalas/BancoFeriadosPage";
import { EquipePage } from "./features/escalas/EquipePage";
import { EscalasPage } from "./features/escalas/EscalasPage";
import { GradePage } from "./features/escalas/GradePage";
import { MinhaEscalaPage } from "./features/escalas/MinhaEscalaPage";
import { MuralPage } from "./features/escalas/MuralPage";
import { PeriodosPage } from "./features/escalas/PeriodosPage";
import { PessoaPage } from "./features/escalas/PessoaPage";
import { PublicarPage } from "./features/escalas/PublicarPage";
import { MeusAjustesPage } from "./features/ponto/AjustesPage";
import { EspelhoPage, MeuEspelhoPage } from "./features/ponto/EspelhoPage";
import { FechamentoPage } from "./features/ponto/FechamentoPage";
import { HojePage } from "./features/ponto/HojePage";
import { IndicadoresPage } from "./features/ponto/IndicadoresPage";
import { MarcarPontoPage } from "./features/ponto/MarcarPontoPage";
import { OcorrenciasPage } from "./features/ponto/OcorrenciasPage";
import { RegrasPage } from "./features/escalas/RegrasPage";
import { CodigosPage } from "./features/contabilidade/CodigosPage";
import { CompetenciaPage } from "./features/contabilidade/CompetenciaPage";
import { EntregaPage } from "./features/contabilidade/EntregaPage";
import { PainelPage } from "./features/contabilidade/PainelPage";
import { ehContador, podeVerContabilidade } from "./lib/contabilidade";
import { podeVerEscalas } from "./lib/escalas";
import { AuthProvider, isAdmin, useAuth, usaEstoque } from "./lib/auth";
import "./tokens.css";
import "./styles.css";

function App() {
  const { user, loading } = useAuth();
  if (loading) return <Loading />;
  // Sem redirecionar a URL: ao expirar o login, a pessoa volta para a mesma tela depois de entrar.
  if (!user) return <LoginPage />;
  // O escritório contábil só usa o módulo Contabilidade (o servidor também recusa as outras telas).
  if (ehContador(user)) {
    return (
      <Routes>
        <Route path="/contabilidade" element={<PainelPage />} />
        <Route path="/contabilidade/competencias/:mes" element={<CompetenciaPage />} />
        <Route path="/contabilidade/entregas/:entregaId" element={<EntregaPage />} />
        <Route path="/conta" element={<AccountPage />} />
        <Route path="*" element={<Navigate to="/contabilidade" replace />} />
      </Routes>
    );
  }
  // DP e Funcionário não usam o estoque: essas telas nem existem para eles (o servidor também recusa).
  const estoque = usaEstoque(user);
  return (
    <Routes>
      <Route path="/" element={<HomePage />} />
      {estoque && <Route path="/inventario" element={<SessionsPage />} />}
      {estoque && <Route path="/sessoes/:sessionId" element={<SessionPage />} />}
      {estoque && <Route path="/sessoes/:sessionId/itens/:itemId" element={<ItemPage />} />}
      {estoque && <Route path="/recebimentos" element={<ReceivingsPage />} />}
      {estoque && <Route path="/recebimentos/:receivingId" element={<ReceivingPage />} />}
      {estoque && <Route path="/consumo" element={<ConsumptionsPage />} />}
      {estoque && <Route path="/consumo/:consumptionId" element={<ConsumptionPage />} />}
      {estoque && <Route path="/perdas" element={<LossesPage />} />}
      {estoque && <Route path="/perdas/:lossId" element={<LossPage />} />}
      {estoque && <Route path="/devolucoes" element={<ReturnsPage />} />}
      {estoque && <Route path="/devolucoes/:returnId" element={<ReturnPage />} />}
      <Route path="/conta" element={<AccountPage />} />
      {podeVerEscalas(user) && <Route path="/escalas" element={<EscalasPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/periodos" element={<PeriodosPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/periodos/:scheduleId" element={<GradePage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/periodos/:scheduleId/publicar" element={<PublicarPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/periodos/:scheduleId/mural" element={<MuralPage />} />}
      <Route path="/minha-escala" element={<MinhaEscalaPage />} />
      <Route path="/ponto" element={<MarcarPontoPage />} />
      <Route path="/ponto/espelho" element={<MeuEspelhoPage />} />
      <Route path="/ponto/ajustes" element={<MeusAjustesPage />} />
      {podeVerEscalas(user) && <Route path="/escalas/espelho" element={<EspelhoPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/fechamento" element={<FechamentoPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/indicadores" element={<IndicadoresPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/hoje" element={<HojePage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/ocorrencias" element={<OcorrenciasPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/equipe" element={<EquipePage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/banco-feriados" element={<BancoFeriadosPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/equipe/:employeeId" element={<PessoaPage />} />}
      {podeVerEscalas(user) && <Route path="/escalas/regras" element={<RegrasPage />} />}
      {podeVerContabilidade(user) && <Route path="/contabilidade" element={<PainelPage />} />}
      {podeVerContabilidade(user) && <Route path="/contabilidade/competencias/:mes" element={<CompetenciaPage />} />}
      {podeVerContabilidade(user) && <Route path="/contabilidade/entregas/:entregaId" element={<EntregaPage />} />}
      {isAdmin(user) && <Route path="/contabilidade/codigos" element={<CodigosPage />} />}
      {isAdmin(user) && <Route path="/configuracao" element={<SettingsPage />} />}
      {isAdmin(user) && <Route path="/configuracao/automacao" element={<AutomacaoPage />} />}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

// Erro pego pela tela de erro: o registro fica com o ErroDaTela (código, tela e tipo), sem a mensagem bruta.
createRoot(document.getElementById("root")!, { onCaughtError: () => undefined }).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <ErroDaTela>
          <App />
        </ErroDaTela>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);

if (import.meta.env.PROD && "serviceWorker" in navigator) {
  void navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}
