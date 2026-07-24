"use client"

import { useEffect, useState } from "react"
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
  showHeader = true,
}: {
  open: boolean
  onClose: () => void
  title?: string
  subtitle?: string
  icon?: React.ReactNode
  children: React.ReactNode
  footer?: React.ReactNode
  size?: "md" | "lg" | "xl"
  variant?: "center" | "drawer"
  showHeader?: boolean
}) {
  const [mounted, setMounted] = useState(open)
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    if (open) {
      setMounted(true)
      const raf1 = requestAnimationFrame(() => {
        const raf2 = requestAnimationFrame(() => {
          setVisible(true)
        })
        return () => cancelAnimationFrame(raf2)
      })
      return () => cancelAnimationFrame(raf1)
    } else {
      setVisible(false)
      const timer = setTimeout(() => {
        setMounted(false)
      }, 200)
      return () => clearTimeout(timer)
    }
  }, [open])

  const handleClose = () => {
    setVisible(false)
    setTimeout(() => {
      onClose()
    }, 200)
  }

  useEffect(() => {
    if (!mounted) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") handleClose()
    }
    document.addEventListener("keydown", onKey)
    document.documentElement.classList.add("modal-open")
    return () => {
      document.removeEventListener("keydown", onKey)
      document.documentElement.classList.remove("modal-open")
    }
  }, [mounted])

  if (!mounted) return null

  const sizeClass =
    variant === "drawer"
      ? cn(
          "h-full w-full max-w-2xl ml-auto rounded-none rounded-l-2xl transition-all duration-200 ease-out",
          visible ? "opacity-100 translate-x-0 scale-100" : "opacity-0 translate-x-12 scale-95",
        )
      : cn(
          "w-full rounded-2xl transition-all duration-200 ease-out my-auto max-h-[90vh]",
          size === "md" && "max-w-lg",
          size === "lg" && "max-w-3xl",
          size === "xl" && "max-w-4xl",
          visible ? "opacity-100 scale-100 translateY(0)" : "opacity-0 scale-95 translateY(12px)",
        )

  return (
    <div
      className={cn(
        "fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm transition-opacity duration-200 ease-out",
        visible ? "opacity-100" : "opacity-0 pointer-events-none",
      )}
      onClick={handleClose}
      role="dialog"
      aria-modal="true"
      aria-label={title || "Modal"}
    >
      <div className={cn("flex w-full justify-center max-h-full", variant === "drawer" ? "h-full" : "")}>
        <div
          className={cn("flex flex-col overflow-hidden bg-card shadow-2xl border border-border/80", sizeClass)}
          onClick={(e) => e.stopPropagation()}
        >
          {/* Header */}
          {showHeader && (
            <div className="flex items-center justify-between gap-4 border-b border-border bg-card px-6 py-4 shrink-0">
              <div className="flex items-center gap-3">
                {icon && (
                  <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary font-bold">
                    {icon}
                  </span>
                )}
                <div>
                  {title && <h2 className="font-display text-lg font-semibold text-foreground text-balance">{title}</h2>}
                  {subtitle && <p className="text-xs font-medium text-muted-foreground">{subtitle}</p>}
                </div>
              </div>
              <button
                onClick={handleClose}
                className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground active:scale-95"
                aria-label="Close"
              >
                <X className="size-4" />
              </button>
            </div>
          )}

          {/* Body */}
          <div className="flex-1 overflow-y-auto p-6">{children}</div>

          {/* Footer */}
          {footer && (
            <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border bg-muted/40 px-6 py-3.5 shrink-0">
              {footer}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
