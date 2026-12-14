/**
 * Qual Posto? — envio automático dos convites por e-mail (pelo seu Gmail).
 * Funciona com a planilha "contatos_postos_RN_emails.csv" (gerada na VM) ou com a lista baixada do painel.
 * 1) Importe o CSV numa planilha do Google (Arquivo › Importar › Separador: ponto e vírgula).
 * 2) Extensões › Apps Script, cole este código, salve e rode "testarComigo" (manda 1 exemplo para você).
 * 3) Rode "enviarLote" (autorize o Gmail). Para mandar todo dia sozinho, rode "agendarDiario" uma vez.
 * Pula postos sem e-mail e os marcados como provável contador. Anota a data na coluna "enviado".
 */
const LOTE = 40;                         // e-mails por execução (2 execuções por dia = 80; o Gmail aceita ~100/dia)
const NOME = "Yago · Qual Posto?";
const SITE = "https://qualposto.usefinai.com.br";
const PULAR_CONTADOR = true;             // false = manda também para os que parecem ser de contador

function assunto_(posto) { return posto + " no Qual Posto? — preço oficial e divulgação grátis"; }

function mensagem_(posto, cidade, link) {
  return "Olá, equipe do " + posto + "!\n\n" +
    "Sou o Yago, de Assú, criador do Qual Posto?, site gratuito que mostra o preço do combustível posto a posto no RN. " +
    "O " + posto + (cidade ? " (" + cidade + ")" : "") + " já aparece lá, com os dados públicos da ANP.\n\n" +
    "Com um cadastro grátis, vocês mesmos informam o preço (quando mudar ou todo dia), ganham o selo de posto verificado " +
    "e aparecem no mapa e na rota de quem procura onde abastecer.\n\n" +
    "Cadastro em 2 minutos (o CNPJ já vem preenchido): " + link + "\n\n" +
    "Encontrei este contato no cadastro público do CNPJ. Se não quiser receber mais mensagens, é só responder \"sair\".\n\n" +
    "Yago — Qual Posto?\n" + SITE;
}

function bonito_(nome) {  // "POSTO SAO JOAO LTDA" -> "Posto Sao Joao"
  return String(nome || "").replace(/\s+(LTDA|EIRELI|ME|EPP|S\/?A)\.?$/i, "").toLowerCase()
    .replace(/(^|\s)\S/g, (l) => l.toUpperCase()).trim();
}

function colunas_(aba) {
  const cab = aba.getRange(1, 1, 1, aba.getLastColumn()).getValues()[0].map(String);
  if (cab.indexOf("enviado") < 0) { aba.getRange(1, cab.length + 1).setValue("enviado"); cab.push("enviado"); }
  const c = {}; cab.forEach((n, i) => c[n] = i);
  if (c.email === undefined) throw new Error("A planilha precisa da coluna email.");
  return c;
}

function montar_(linha, c) {
  const posto = bonito_(linha[c.posto] || linha[c.razao_social] || "seu posto");
  const cidade = c.cidade !== undefined ? String(linha[c.cidade] || "") : "";
  if (c.assunto !== undefined && c.mensagem !== undefined && linha[c.mensagem]) {   // lista baixada do painel
    return { assunto: String(linha[c.assunto]), texto: String(linha[c.mensagem]) };
  }
  const cnpj = String(linha[c.cnpj] || "").replace(/\D/g, "").padStart(14, "0");
  return { assunto: assunto_(posto), texto: mensagem_(posto, cidade, SITE + "/p/" + cnpj) };
}

function enviarLote() {
  const aba = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  const c = colunas_(aba);
  const dados = aba.getDataRange().getValues();
  let enviados = 0;
  for (let r = 1; r < dados.length && enviados < LOTE; r++) {
    const l = dados[r];
    const email = String(l[c.email] || "").trim();
    if (l[c.enviado] || !email || email.indexOf("@") < 0) continue;
    if (PULAR_CONTADOR && c.provavel_contador !== undefined && String(l[c.provavel_contador]) === "sim") continue;
    if (MailApp.getRemainingDailyQuota() < 5) { Logger.log("Cota do dia acabando; continua amanhã."); break; }
    const m = montar_(l, c);
    try {
      GmailApp.sendEmail(email, m.assunto, m.texto, { name: NOME });
      aba.getRange(r + 1, c.enviado + 1).setValue(new Date());
      enviados++;
      Utilities.sleep(3000);             // ritmo de pessoa, não de robô
    } catch (e) {
      aba.getRange(r + 1, c.enviado + 1).setValue("erro: " + e.message);
    }
  }
  Logger.log(enviados + " convite(s) enviados.");
}

function testarComigo() {             // manda o 1º convite da lista para o seu próprio e-mail, para conferir
  const aba = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  const c = colunas_(aba);
  const l = aba.getDataRange().getValues().slice(1).find((x) => String(x[c.email] || "").indexOf("@") > 0);
  const m = montar_(l, c);
  GmailApp.sendEmail(Session.getActiveUser().getEmail(), "[TESTE] " + m.assunto, m.texto, { name: NOME });
  Logger.log("Exemplo enviado para " + Session.getActiveUser().getEmail());
}

function agendarDiario() {
  ScriptApp.getProjectTriggers().forEach((t) => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger("enviarLote").timeBased().everyDays(1).atHour(9).create();
  ScriptApp.newTrigger("enviarLote").timeBased().everyDays(1).atHour(15).create();
}
