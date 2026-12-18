/** True while the focus is in a field, so a preview that opens must not take it. */
export const isTyping = () =>
  document.activeElement instanceof HTMLElement &&
  document.activeElement.matches("input, textarea, select, [contenteditable='true']");
