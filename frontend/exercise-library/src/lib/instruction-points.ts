/**
 * An exercise instruction cut into its sentences, for a bullet list (EL-D-024).
 *
 * The prescription PDF cuts the same way: backend/app/services/instruction_points.py.
 * Change both together; the cases in both tests are the same.
 * No regex lookbehind here: older Safari cannot read it and the page would break.
 */

// Written out, because \s is not the same set in Python and in JavaScript.
const SPACES = /([\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+)/;
const LINE_BREAK = /[\r\n]/;
const ENDS = /[.!?\u0964\u06d4\u061f]$/; // . ! ? and the Hindi and Urdu marks
// A dot that ends no sentence: a short form, or a number ("10. ").
const DOT_GOES_ON = /(?:^|[^\p{L}\p{N}_])(?:e\.g|i\.e|approx|vs|etc|no|\p{Nd}+)\.$/iu;
const LIST_MARK = /^(?:[-\u2022*]|\p{Nd}+(?:\)|\.(?!\p{Nd})))/u; // "2.5 kg" is no list mark
const SMALL_LETTER = /^\p{Lowercase}/u;

/** The points of a text, in order. Fewer than two: show the text as it is. */
export function instructionPoints(text: string | null | undefined): string[] {
  // words at the even places, the white space between them at the odd ones
  let parts = (text ?? "").split(SPACES);
  if (!parts[0]) parts = parts.slice(2);
  if (parts.length && !parts[parts.length - 1]) parts = parts.slice(0, -2);
  if (!parts.length) return [];

  const sentences = [parts[0]];
  let ownList = LIST_MARK.test(parts[0]);
  for (let i = 2; i < parts.length; i += 2) {
    const [last, gap, word] = [parts[i - 2], parts[i - 1], parts[i]];
    const newLine = LINE_BREAK.test(gap);
    if (newLine && LIST_MARK.test(word)) ownList = true;
    if ((newLine || ENDS.test(last)) && !SMALL_LETTER.test(word) && !DOT_GOES_ON.test(last)) {
      sentences.push(word);
    } else {
      sentences[sentences.length - 1] += gap + word;
    }
  }
  if (ownList) return [parts.join("")];

  const points: string[] = [];
  for (const sentence of sentences) {
    // one word: "Hold."
    if (points.length && !SPACES.test(sentence)) points[points.length - 1] += " " + sentence;
    else points.push(sentence);
  }
  return points;
}
