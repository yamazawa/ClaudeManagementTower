/**
 * 入力中の内容の保存（下書き）
 *
 * 指示内容などの入力欄の内容を、開始・送信の前でもサーバーに保存し、端末間で共有する。
 * 項目の表示時と、画面に戻った時（別タブ・別アプリからの復帰）にサーバーの下書きを読み直す。
 * 保存は入力が止まってから送り、入力のたびには通信しない。
 * 開始・送信を受け付けたらサーバー側で下書きを消し、以降は実際に送った内容を表示する。
 */

// 下書きの種類（APIのパスの一部）
const DRAFT_KINDS = { mr: "mr", cli: "cli", idea: "idea" };

// 入力が止まってから保存するまでの待ち時間
const DRAFT_SAVE_DELAY_MS = 800;

// 表示中の入力欄と下書きの結び付き（キーは種類とID）
const draftBindings = new Map();

function draftUrl(kind, id) {
  return `/api/drafts/${kind}/${id}`;
}

function draftBindingKey(kind, id) {
  return `${kind}.${id}`;
}

/**
 * 入力欄と下書きを結び付ける
 *
 * サーバーに下書きがあれば入力欄に戻し、無ければ入力欄の内容をそのまま残す。
 * 入力が止まったら保存し、入力欄から離れたら待たずに保存する。
 * 同じ項目の再描画では、保存前の入力中の内容を引き継ぐ。
 */
function bindDraft(input, kind, id) {
  const key = draftBindingKey(kind, id);
  const binding = { input, kind, id, base: input.value, revision: 0, timer: null, saving: null };
  const previous = draftBindings.get(key);
  let pending = null;
  if (previous && isDraftBusy(previous)) {
    input.value = previous.input.value;
    pending = settleBinding(previous);
  }
  draftBindings.set(key, binding);
  input.addEventListener("input", () => {
    binding.revision += 1;
    scheduleDraftSave(binding);
  });
  input.addEventListener("blur", () => flushDraftSave(binding));
  loadDraftInto(binding, pending);
}

/**
 * サーバーの下書きを入力欄に反映する
 *
 * 読み込み中に入力された場合は、入力中の内容を優先して反映しない。
 * 下書きが無い場合は、表示時の内容（前回の指示など）に戻す。
 */
async function loadDraftInto(binding, pending = null) {
  const revision = binding.revision;
  await pending;
  const draft = await fetch(draftUrl(binding.kind, binding.id))
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  if (!draft || revision !== binding.revision || isDraftBusy(binding)) return;
  const value = draft.content ?? binding.base;
  if (binding.input.value !== value) binding.input.value = value;
}

function isDraftBusy(binding) {
  return binding.timer !== null || binding.saving !== null;
}

function scheduleDraftSave(binding) {
  clearTimeout(binding.timer);
  binding.timer = setTimeout(() => flushDraftSave(binding), DRAFT_SAVE_DELAY_MS);
}

/**
 * 保存待ちの下書きをすぐに保存する
 *
 * 保存待ちが無ければ何もしない。
 * 保存できなくても入力は続けられるため、失敗は無視する。
 */
async function flushDraftSave(binding, options = {}) {
  if (binding.timer === null) return binding.saving;
  clearTimeout(binding.timer);
  binding.timer = null;
  const request = fetch(draftUrl(binding.kind, binding.id), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content: binding.input.value }),
    keepalive: Boolean(options.keepalive),
  }).catch(() => null);
  binding.saving = request;
  await request;
  if (binding.saving === request) binding.saving = null;
}

/**
 * 開始・送信の前に、保存待ち・保存中の下書きを確定させる
 *
 * 送信後に古い保存が届いて、サーバーが消した下書きを作り直さないようにする。
 */
async function settleDraft(kind, id) {
  const binding = draftBindings.get(draftBindingKey(kind, id));
  if (binding) await settleBinding(binding);
}

async function settleBinding(binding) {
  await flushDraftSave(binding);
  await binding.saving;
}

/**
 * 送信を受け付けた後、入力欄の表示時の内容を送った内容に合わせる
 *
 * 以降に下書きが無い場合は、送った内容（CLIでは空欄）を表示する。
 */
function markDraftSent(kind, id, sentValue) {
  const binding = draftBindings.get(draftBindingKey(kind, id));
  if (binding) binding.base = sentValue;
}

/**
 * 表示中の入力欄の下書きを読み直す
 *
 * 画面から外れた入力欄は結び付きを外す。
 * 入力中（フォーカス中・保存待ち）の入力欄は読み直さない。
 */
function refreshBoundDrafts() {
  for (const [key, binding] of draftBindings) {
    if (!binding.input.isConnected) {
      draftBindings.delete(key);
      continue;
    }
    if (document.activeElement === binding.input || isDraftBusy(binding)) continue;
    loadDraftInto(binding);
  }
}

function flushAllDrafts() {
  for (const binding of draftBindings.values()) flushDraftSave(binding, { keepalive: true });
}

window.addEventListener("focus", refreshBoundDrafts);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") refreshBoundDrafts();
  else flushAllDrafts();
});
window.addEventListener("pagehide", flushAllDrafts);
