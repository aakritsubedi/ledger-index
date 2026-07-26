'use client'

import { CircleAlert, FileText, LoaderCircle, Trash2 } from 'lucide-react'

export interface Document {
  id: string
  name: string
  fileNames?: string[]
  batchId?: string
  status?: 'uploading' | 'processing' | 'ready' | 'error'
  error?: string
  result?: import('@/components/account-details').BatchResult
}

interface DocumentListProps {
  documents: Document[]
  selectedDoc: string | null
  onSelect: (id: string) => void
  onDelete: (id: string) => void
}

export function DocumentList({ documents, selectedDoc, onSelect, onDelete }: DocumentListProps) {
  return (
    <div className="space-y-1">
      {documents.map(document => {
        const selected = selectedDoc === document.id
        return (
          <div
            key={document.id}
            className={`group flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors ${selected ? 'bg-sidebar-accent text-sidebar-accent-foreground' : 'text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground'}`}
          >
            <button
              onClick={() => onSelect(document.id)}
              className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
              aria-pressed={selected}
            >
              <span className={`grid size-8 shrink-0 place-items-center rounded-md border ${selected ? 'border-border bg-background' : 'border-transparent bg-muted/70'}`}>
                <FileText className="size-3.5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-foreground">
                  {document.name.replace(/\.pdf$/i, '')}
                </span>
                <span className="mt-0.5 flex items-center gap-1 text-[11px] text-muted-foreground">
                  {document.status === 'ready' ? (
                    <><span className="size-1.5 rounded-full bg-emerald-500" /> Ready{document.fileNames && document.fileNames.length > 1 ? ` · ${document.fileNames.length} PDFs` : ''}</>
                  ) : document.status === 'error' ? (
                    <><CircleAlert className="size-3 text-destructive" /> Error</>
                  ) : (
                    <><LoaderCircle className="size-3 animate-spin" /> {document.status === 'uploading' ? 'Uploading' : 'Indexing'}</>
                  )}
                </span>
              </span>
            </button>
            <button
              onClick={() => onDelete(document.id)}
              className="grid size-7 shrink-0 place-items-center rounded-md opacity-0 hover:bg-background group-hover:opacity-100 focus:opacity-100"
              aria-label={`Delete ${document.name}`}
            >
              <Trash2 className="size-3.5" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
