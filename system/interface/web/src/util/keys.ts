/** Whether a key belongs to an input method (Chinese, Japanese, Korean): its Enter picks a word, nothing more.
 *  Safari ends the composition before it sends that Enter, and marks it only with key code 229. */
export const composing = (e: KeyboardEvent): boolean => e.isComposing || e.keyCode === 229
