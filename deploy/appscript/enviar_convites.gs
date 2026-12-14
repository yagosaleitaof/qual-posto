/**
 * Qual Posto? — envio automático dos convites por e-mail (pelo seu Gmail).
 * 1) Importe o CSV "convites-email-AAAA-MM-DD.csv" numa planilha do Google (Arquivo › Importar › separador ";").
 * 2) Extensões › Apps Script, cole este código, salve e rode "enviarLote" uma vez (autorize o acesso ao Gmail).
 * 3) Para mandar todo dia sozinho: rode "agendarDiario" uma vez.
 * O Gmail comum aceita ~100 destinatários por dia em scripts; o lote para antes disso.
 */
const LOTE = 40;                  // e-mails por execução (2 execuções por dia = 80)
const NOME = "Yago · Qual Posto?";

function enviarLote() {
  const aba = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  const dados = aba.getDataRange().getValues();
  const cab = dados[0].map(String);
  const c = (n) => cab.indexOf(n);
  const iEmail = c("email"), iAssunto = c("assunto"), iMsg = c("mensagem"), iEnv = c("enviado");
  if ([iEmail, iAssunto, iMsg, iEnv].some((i) => i < 0)) throw new Error("A planilha precisa das colunas email, assunto, mensagem e enviado.");
  let enviados = 0;
  for (let r = 1; r < dados.length && enviados < LOTE; r++) {
    if (dados[r][iEnv] || !dados[r][iEmail]) continue;
    if (MailApp.getRemainingDailyQuota() < 5) { Logger.log("Cota do dia acabando; continua amanhã."); break; }
    try {
      GmailApp.sendEmail(String(dados[r][iEmail]).trim(), String(dados[r][iAssunto]), String(dados[r][iMsg]), { name: NOME });
      aba.getRange(r + 1, iEnv + 1).setValue(new Date());
      enviados++;
      Utilities.sleep(3000);       // ritmo de pessoa, não de robô
    } catch (e) {
      aba.getRange(r + 1, iEnv + 1).setValue("erro: " + e.message);
    }
  }
  Logger.log(enviados + " convite(s) enviados.");
}

function agendarDiario() {
  ScriptApp.getProjectTriggers().forEach((t) => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger("enviarLote").timeBased().everyDays(1).atHour(9).create();
  ScriptApp.newTrigger("enviarLote").timeBased().everyDays(1).atHour(15).create();
}
