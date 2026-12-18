import { createContext, useContext } from 'react'

export type FeedbackTone = 'success' | 'error' | 'pending' | 'info'
export const FeedbackContext = createContext<(tone: FeedbackTone, text: string) => void>(() => {})
export function useFeedback() {
  return useContext(FeedbackContext)
}
