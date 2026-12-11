export interface Cidade { ibge: number; uf: string; nome: string; lat?: number; lng?: number }
export interface Anuncio { id: number; tipo: string; titulo: string; texto: string; imagem: string; link: string; formato?: string; lugar?: string; ordem?: number }
export interface PostoLista {
  id: number; nome: string; razao: string; bandeira: string; endereco: string; bairro: string; lat: number | null; lng: number | null;
  preco: number | null; dia: string | null; dias: number | null; fonte: string | null; selo: string; preco_id: number | null;
  nota: number | null; avaliacoes: number; verificado: boolean; anuncio?: Anuncio; geo_aprox?: boolean; destaque?: boolean;
}
export interface ListaCidade {
  cidade: Cidade; produto: string; produto_nome: string; hoje: string; tem_hoje: boolean; ultima: string | null; ultima_br: string;
  aviso: string | null; menor: number | null; media: number | null; postos: PostoLista[]; total: number; com_preco: number;
  patrocinados: PostoLista[]; banners: Anuncio[]; media_estado: number | null;
  referencia: { preco: number; texto: string } | null;
}
export interface Combustivel {
  autor: { nome: string; estrelas: number; nivel: string } | null;
  produto: string; nome: string; preco: number; dia: string; fonte: string; selo: string; preco_id: number; confirma: number;
  contesta: number; meu_voto: number; meu: boolean;
}
export interface PostoDetalhe {
  id: number; nome: string; razao: string; cnpj: string; bandeira: string; endereco: string; complemento: string; bairro: string;
  cep: string; cidade: Cidade; lat: number | null; lng: number | null; telefone: string; horario: string; servicos: string[];
  verificado: boolean; combustiveis: Combustivel[]; historico: Record<string, [string, number][]>;
  avaliacao: { n: number; nota?: number; atendimento?: number | null; banheiro?: number | null; bomba?: number | null };
  minha_avaliacao: { nota: number; atendimento: number | null; banheiro: number | null; bomba: number | null } | null; favorito: boolean;
}
export interface Publico {
  site: string; turnstile: string; exige_login: boolean; produtos: Record<string, string>; contato: string; visitas?: number | null;
  eu: { id: number; rep: number; cidade: number | null; admin: boolean } | null; posto: boolean; push: string | null;
}
export interface Marca { id: string; lat: number; lng: number; titulo: string; texto: string; cor: string; raio?: number; dica?: string }
export interface ControleMapa {
  marcas(lista: Marca[], aoClicar?: (id: string) => void): void;
  linha(id: string, pts: [number, number][], cor?: string, tracejada?: boolean): void;
  tirar(id: string): void; enquadrar(pts: [number, number][]): void; focar(la: number, lo: number, z?: number): void;
  abrir(id: string): void; voceAqui(la: number, lo: number): void; ajustar(): void;
  pino(la: number, lo: number, aoMover: (la: number, lo: number) => void): void;
}

export interface PrecoComb { preco: number; dia: string; dias: number; fonte: string; selo: string; preco_id: number }
export interface PostoTudo extends PostoLista { combustiveis: Record<string, PrecoComb | null>; ultimo: string | null }
export interface ResumoComb { produto: string; nome: string; menor: number | null; media: number | null; com_preco: number;
  ref: { preco: number; texto: string } | null }
export interface ListaTudo {
  cidade: Cidade; hoje: string; tem_hoje: boolean; ultima: string | null; ultima_br: string; aviso: string | null;
  produtos: ResumoComb[]; postos: PostoTudo[]; total: number; com_preco: number; patrocinados: PostoTudo[]; banners: Anuncio[];
}
