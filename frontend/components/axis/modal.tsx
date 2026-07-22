"use client"

import { useEffect } from "react"
import { X } from "lucide-react"
import { cn } from "@/lib/utils"

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  icon,
  children,
  footer,
  size = "lg",
  variant = "center",
}: {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  icon?: React.ReactNode
  children: React.ReactNode
  footer?: React.ReactNode
  size?: "md" | "lg" | "xl"
  variant?: "center" | "drawer"
}) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    }
    document.addEventListener("keydown", onKey)
    document.body.style.overflow = "hidden"
    return () => {
      document.removeEventListener("keydown", onKey)
      document.body.style.overflow = ""
    }
  }, [open, onClose])

  if (!open) return null

  const sizeClass =
    variant === "drawer"
      ? "h-full w-full max-w-2xl ml-auto rounded-none rounded-l-2xl animate-fade-in"
      : cn(
          "w-full rounded-2xl animate-scale-in my-8",
          size === "md" && "max-w-lg",
          size === "lg" && "max-w-3xl",
          size === "xl" && "max-w-5xl",
        )

  return (
    <div
      className="fixed inset-0 z-50 flex bg-slate-900/50 backdrop-blur-sm animate-fade-in"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className={cn("flex w-full", variant === "center" ? "items-start justify-center overflow-y-auto p-4" : "")}>
        <div
          className={cn("flex flex-col overflow-hidden bg-card shadow-2xl", sizeClass)}
          onClick={(e) => e.stopPropagation()}
        >
          <div className="flex items-start justify-between gap-4 border-b border-border bg-card px-6 py-4">
            <div className="flex items-center gap-3">
              {icon && (
                <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
                  {icon}
                </span>
              )}
              <div>
                <h2 className="font-display text-lg font-semibold text-foreground text-balance">{title}</h2>
                {subtitle && <p className="text-sm text-muted-foreground">{subtitle}</p>}
              </div>
            </div>
            <button
              onClick={onClose}
              className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground active:scale-95"
              aria-label="Close"
            >
              <X className="size-4" />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>

          {footer && (
            <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border bg-muted/40 px-6 py-4">
              {footer}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
