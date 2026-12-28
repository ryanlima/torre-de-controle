// Contrato painel <-> worker, declarado uma vez.
export {}

declare module 'orca' {
  interface PluginRequests {
    /** Roda `torre.py painel` e devolve o painel.json (cards, abas, WIP, histórico). */
    'torre.dados': { output: Record<string, unknown> }
    /** Traz para a frente a aba do Orca do card. */
    'torre.aba': { input: { handle: string }; output: { ok: boolean; erro?: string } }
    /** Abre PR ou task no Chrome, no perfil da empresa. */
    'torre.abrir': { input: { url: string }; output: { ok: boolean; erro?: string } }
    /** Marca o card como concluido pelo torre.py. */
    'torre.concluir': { input: { task: string }; output: { ok: boolean; erro?: string } }
    /** Fecha a aba de um agente parado e guarda a sessão no card (torre.py estacionar --aplicar). */
    'torre.estacionar': { input: { task: string }; output: { ok: boolean; erro?: string; saida?: string } }
    /** Reabre a conversa do card estacionado numa aba nova (torre.py retomar --aplicar). */
    'torre.retomar': { input: { task: string }; output: { ok: boolean; erro?: string; saida?: string } }
    /** Manda texto (com Enter) para a aba do agente do card ou para a aba "Torre de controle". */
    'torre.enviar': { input: { destino: 'agente' | 'torre'; handle?: string; task?: string; texto: string }; output: { ok: boolean; erro?: string } }
  }
}
