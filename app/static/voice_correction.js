/**
 * 音声入力の手直しの検出（純粋な関数のみ）
 *
 * 音声入力で追記した直後の入力欄の内容（基準）と、現在の内容を文字単位で比べ、
 * 音声入力で追記した範囲の中で置き換わった部分（例：「異臭」→「Issue」）を誤変換の候補として取り出す。
 * 追記だけ・削除だけの変更は候補にしない。
 * 画面の操作・辞書への登録は voice_input_control.js が行う。
 */

// 候補にする文字列の最大の長さ（直す前・直した後のどちらもこの長さ以下に限る）
const VOICE_CORRECTION_MAX_LENGTH = 20;
// 置き換わった部分の間に挟まる一致した文字（語の文字に限る）がこの数以下なら、1つの置き換えにまとめる（例：「まーじ」→「マージ」）
const VOICE_CORRECTION_MERGE_GAP = 1;
// 文字単位の比較の表の最大の大きさ（超えたら一致しない部分全体を1つの置き換えとみなす）
const VOICE_CORRECTION_DIFF_MAX_CELLS = 1_000_000;
// 置き換えを語の切れ目まで広げる文字の種類（英数字・漢字・カタカナ）
// 語の途中で切れた候補（「Mr」→「MR」の「r」→「R」、「課題」→「議題」の「課」→「議」）を語全体にするため。
// ひらがなは助詞を巻き込むため広げない。
const VOICE_CORRECTION_WORD_CLASSES = [/[A-Za-z0-9_]/, /\p{Script=Han}/u, /[\p{Script=Katakana}ー]/u];

/**
 * 2つの文字列を文字単位で比べ、変わった部分の一覧を返す
 *
 * 各要素は { oldStart, oldEnd, newStart, newEnd } で、before[oldStart, oldEnd) が after[newStart, newEnd) に変わったことを表す。
 * 先頭・末尾の一致部分を除いてから最長共通部分列で比べる。
 */
function diffVoiceText(before, after) {
  if (before === after) return [];
  const prefix = commonVoicePrefixLength(before, after);
  const suffix = commonVoiceSuffixLength(before, after, prefix);
  const oldMiddle = before.slice(prefix, before.length - suffix);
  const newMiddle = after.slice(prefix, after.length - suffix);
  const hunks = diffVoiceMiddle(oldMiddle, newMiddle).map((h) => ({
    oldStart: h.oldStart + prefix,
    oldEnd: h.oldEnd + prefix,
    newStart: h.newStart + prefix,
    newEnd: h.newEnd + prefix,
  }));
  return mergeVoiceHunks(before, hunks, VOICE_CORRECTION_MERGE_GAP);
}

function commonVoicePrefixLength(a, b) {
  const max = Math.min(a.length, b.length);
  let i = 0;
  while (i < max && a[i] === b[i]) i += 1;
  return i;
}

function commonVoiceSuffixLength(a, b, prefix) {
  const max = Math.min(a.length, b.length) - prefix;
  let i = 0;
  while (i < max && a[a.length - 1 - i] === b[b.length - 1 - i]) i += 1;
  return i;
}

/**
 * 先頭・末尾の一致を除いた部分を最長共通部分列で比べる
 */
function diffVoiceMiddle(a, b) {
  if (!a.length || !b.length || (a.length + 1) * (b.length + 1) > VOICE_CORRECTION_DIFF_MAX_CELLS) {
    return a.length || b.length ? [{ oldStart: 0, oldEnd: a.length, newStart: 0, newEnd: b.length }] : [];
  }
  const width = b.length + 1;
  // lcs[i * width + j]：a[i:]とb[j:]の最長共通部分列の長さ
  const lcs = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      lcs[i * width + j] =
        a[i] === b[j] ? lcs[(i + 1) * width + j + 1] + 1 : Math.max(lcs[(i + 1) * width + j], lcs[i * width + j + 1]);
    }
  }
  const hunks = [];
  let hunk = null;
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      hunk = null;
      i += 1;
      j += 1;
      continue;
    }
    if (!hunk) {
      hunk = { oldStart: i, oldEnd: i, newStart: j, newEnd: j };
      hunks.push(hunk);
    }
    if (j >= b.length || (i < a.length && lcs[(i + 1) * width + j] >= lcs[i * width + j + 1])) {
      i += 1;
      hunk.oldEnd = i;
    } else {
      j += 1;
      hunk.newEnd = j;
    }
  }
  return hunks;
}

/**
 * 間の一致した文字がgap以下で、間の文字がすべて語の文字（英数字・漢字・カタカナ）の変更をまとめる
 *
 * 助詞（ひらがな）・空白・句読点を挟む変更は、別の語の変更としてまとめない（「異臭の回発」→「Issueの開発」）。
 */
function mergeVoiceHunks(before, hunks, gap) {
  const merged = [];
  for (const hunk of hunks) {
    const last = merged[merged.length - 1];
    const between = last ? [...before.slice(last.oldEnd, hunk.oldStart)] : [];
    if (last && between.length <= gap && between.every((ch) => voiceWordClass(ch) >= 0)) {
      last.oldEnd = hunk.oldEnd;
      last.newEnd = hunk.newEnd;
    } else {
      merged.push({ ...hunk });
    }
  }
  return merged;
}

/**
 * 変更前の位置を変更後の位置に写す
 *
 * 範囲の始まり（isEnd=false）は、その位置への追記を範囲の外（前）として扱う。
 * 範囲の終わり（isEnd=true）は、その位置への追記を範囲の外（後）として扱う。
 * 変更された部分の途中の位置は、変更後の部分の端に写す。
 */
function mapVoiceTextPosition(hunks, position, isEnd) {
  let delta = 0;
  for (const h of hunks) {
    const beforePosition = h.oldEnd < position || (h.oldEnd === position && (h.oldStart < position || !isEnd));
    if (beforePosition) {
      delta = h.newEnd - h.oldEnd;
      continue;
    }
    if (h.oldStart >= position) break;
    return isEnd ? h.newEnd : h.newStart;
  }
  return position + delta;
}

/**
 * 範囲（{ start, end }）の一覧を変更後の位置に写す
 *
 * 空になった範囲は捨て、重なる・接する範囲はまとめる。
 */
function remapVoiceSegments(hunks, segments) {
  const mapped = segments.map((s) => ({
    start: mapVoiceTextPosition(hunks, s.start, false),
    end: mapVoiceTextPosition(hunks, s.end, true),
  }));
  return normalizeVoiceSegments(mapped);
}

function normalizeVoiceSegments(segments) {
  const sorted = segments.filter((s) => s.end > s.start).sort((a, b) => a.start - b.start);
  const merged = [];
  for (const s of sorted) {
    const last = merged[merged.length - 1];
    if (last && s.start <= last.end) last.end = Math.max(last.end, s.end);
    else merged.push({ ...s });
  }
  return merged;
}

/**
 * 音声入力の範囲の中で置き換わった部分を、誤変換の候補として返す
 *
 * hunksはdiffVoiceText(before, after)の結果、segmentsはbefore上の音声入力の範囲。
 * 変更前の部分が音声入力の範囲に収まり、変更前・変更後のどちらも空白以外を含み、
 * どちらもmaxLength以下の置き換えに限る。同じ組は1つにまとめる。
 */
function findVoiceCorrections(before, after, hunks, segments, maxLength = VOICE_CORRECTION_MAX_LENGTH) {
  const found = [];
  const keys = new Set();
  for (const hunk of hunks) {
    const segment = segments.find((s) => s.start <= hunk.oldStart && hunk.oldEnd <= s.end);
    if (!segment || hunk.oldStart === hunk.oldEnd || hunk.newStart === hunk.newEnd) continue;
    const h = expandVoiceHunkToWord(before, after, hunk, segment);
    const wrong = before.slice(h.oldStart, h.oldEnd);
    const correct = after.slice(h.newStart, h.newEnd);
    if (!wrong.trim() || !correct.trim() || wrong.length > maxLength || correct.length > maxLength) continue;
    const key = voiceCorrectionKey({ wrong, correct });
    if (keys.has(key)) continue;
    keys.add(key);
    found.push({ wrong, correct });
  }
  return found;
}

/**
 * 語の途中で切れた置き換えを、音声入力の範囲内で語の切れ目まで広げる
 *
 * 隣の文字が、置き換えの端の文字（変更前・変更後のどちらか）と同じ種類なら広げる。
 * 置き換えの前後は一致した文字のため、変更前・変更後を同じ文字数だけ広げる。
 */
function expandVoiceHunkToWord(before, after, hunk, segment) {
  const h = { ...hunk };
  const sameClass = (neighbor, ...edges) => {
    const cls = voiceWordClass(neighbor);
    return cls >= 0 && edges.some((ch) => voiceWordClass(ch) === cls);
  };
  while (h.oldStart > segment.start && sameClass(before[h.oldStart - 1], before[h.oldStart], after[h.newStart])) {
    h.oldStart -= 1;
    h.newStart -= 1;
  }
  while (h.oldEnd < segment.end && sameClass(before[h.oldEnd], before[h.oldEnd - 1], after[h.newEnd - 1])) {
    h.oldEnd += 1;
    h.newEnd += 1;
  }
  return h;
}

/**
 * 文字の種類（VOICE_CORRECTION_WORD_CLASSESの番号。どれでもなければ-1）
 */
function voiceWordClass(ch) {
  if (ch === undefined) return -1;
  return VOICE_CORRECTION_WORD_CLASSES.findIndex((re) => re.test(ch));
}

/**
 * 候補の組を識別するキー（辞書は英字の大文字小文字を区別しないため、直す前は小文字にする）
 */
function voiceCorrectionKey(correction) {
  return JSON.stringify([correction.wrong.toLowerCase(), correction.correct]);
}

/**
 * 提案しない候補を除く
 *
 * 直す前の文字列が辞書に登録済みの候補（辞書は同じ誤変換の文字列を2つ登録できない）と、
 * 無視した組（ignoredKeysはvoiceCorrectionKeyの一覧）を除く。
 */
function filterVoiceCorrections(corrections, dictionaryEntries, ignoredKeys) {
  const registered = new Set(dictionaryEntries.map((e) => e.wrong.toLowerCase()));
  const ignored = new Set(ignoredKeys);
  return corrections.filter((c) => !registered.has(c.wrong.toLowerCase()) && !ignored.has(voiceCorrectionKey(c)));
}

/**
 * 表示中の提案に新しい提案を加える
 *
 * 新しい提案を先頭に置き、同じ組は新しい方を残し、max件を超えた古い提案は捨てる。
 */
function mergeVoiceCorrectionSuggestions(current, added, max) {
  const addedKeys = new Set(added.map(voiceCorrectionKey));
  return [...added, ...current.filter((c) => !addedKeys.has(voiceCorrectionKey(c)))].slice(0, max);
}
