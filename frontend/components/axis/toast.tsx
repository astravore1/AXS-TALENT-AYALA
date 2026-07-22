"use client"

import { CheckCircle2, X } from "lucide-react"

interface ToastProps {
  message: string | null
  onClose?: () => void
}

export function Toast({ message, onClose }: ToastProps) {
  if (!message) return null

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-6 right-6 z-[100] flex items-center gap-3 rounded-xl border border-border bg-card px-4 py-3 shadow-lg animate-in slide-in-from-bottom-4"
    >
      <CheckCircle2 className="h-5 w-5 text-success" aria-hidden="true" />
      <span className="text-sm font-medium text-foreground">{message}</span>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Dismiss notification"
          className="ml-2 rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  )
}
