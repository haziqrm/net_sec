/** Text with `backticked` parts as <code>. Rendered as text, never as HTML. @param {{text: string}} props */
export default function WithCode({ text }) {
  return text.split(/`([^`]+)`/).map((part, i) => (i % 2 ? <code key={i}>{part}</code> : part));
}
