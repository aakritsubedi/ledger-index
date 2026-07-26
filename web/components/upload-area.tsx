'use client'

import { useRef, useState } from 'react'
import { AlertCircle, ArrowRight, ArrowUp, FileSearch, Link2, Loader2, LockKeyhole, Sparkles } from 'lucide-react'

interface UploadAreaProps {
  onUpload: (files: File[]) => Promise<void> | void
  onConnectBatch: (batchId: string) => Promise<void> | void
}

export function UploadArea({ onUpload, onConnectBatch }: UploadAreaProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isUploading, setIsUploading] = useState(false)
  const [uploadingCount, setUploadingCount] = useState(0)
  const [batchId, setBatchId] = useState('')
  const [isConnecting, setIsConnecting] = useState(false)

  const validateFiles = (files: File[]) => {
    if (!files.length) return false
    const invalidFile = files.find(file => !file.name.toLowerCase().endsWith('.pdf'))
    if (invalidFile) {
      setError(`${invalidFile.name} is not a PDF.`)
      return false
    }
    const oversizedFile = files.find(file => file.size > 50 * 1024 * 1024)
    if (oversizedFile) {
      setError(`${oversizedFile.name} is larger than 50 MB.`)
      return false
    }
    return true
  }

  const handleUpload = async (files: File[]) => {
    if (!validateFiles(files)) return
    setError(null)
    setIsUploading(true)
    setUploadingCount(files.length)
    try {
      await onUpload(files)
    } catch (uploadError) {
      setError(uploadError instanceof Error ? uploadError.message : 'Upload failed')
    } finally {
      setIsUploading(false)
      setUploadingCount(0)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const handleConnectBatch = async (event: React.FormEvent) => {
    event.preventDefault()
    const normalizedBatchId = batchId.trim()
    if (!normalizedBatchId) {
      setError('Enter a batch ID to continue.')
      return
    }

    setError(null)
    setIsConnecting(true)
    try {
      await onConnectBatch(normalizedBatchId)
    } catch (connectError) {
      setError(connectError instanceof Error ? connectError.message : 'Unable to open this batch')
    } finally {
      setIsConnecting(false)
    }
  }

  return (
    <div className="w-full">
      <div className="mx-auto max-w-2xl text-center">
        <div className="mx-auto mb-6 grid size-12 place-items-center rounded-2xl border border-border bg-card shadow-sm">
          <FileSearch className="size-5" />
        </div>
        <h1 className="text-balance text-3xl font-semibold tracking-[-0.035em] sm:text-4xl">
          Ask your documents anything.
        </h1>
        <p className="mx-auto mt-3 max-w-lg text-sm leading-6 text-muted-foreground sm:text-[15px]">
          Add one or more bank statements and get clear answers backed by a visible analysis trail—not a black box.
        </p>
      </div>

      <div
        onDragOver={event => { event.preventDefault(); setIsDragging(true) }}
        onDragLeave={event => { event.preventDefault(); setIsDragging(false) }}
        onDrop={event => {
          event.preventDefault()
          setIsDragging(false)
          const files = Array.from(event.dataTransfer.files)
          if (files.length) void handleUpload(files)
        }}
        onClick={() => !isUploading && fileInputRef.current?.click()}
        className={`group relative mx-auto mt-10 max-w-2xl cursor-pointer overflow-hidden rounded-2xl border bg-card p-2 shadow-[0_18px_60px_-30px_oklch(0_0_0/0.3)] transition-all ${isDragging ? 'border-foreground/40 ring-4 ring-foreground/5' : 'border-border hover:border-foreground/20'} ${isUploading ? 'cursor-wait' : ''}`}
      >
        <div className={`flex min-h-36 flex-col items-center justify-center rounded-xl border border-dashed px-5 py-7 transition-colors ${isDragging ? 'border-foreground/30 bg-muted' : 'border-border bg-muted/25 group-hover:bg-muted/50'}`}>
          <span className="mb-3 grid size-9 place-items-center rounded-lg border border-border bg-background shadow-xs">
            {isUploading ? <Loader2 className="size-4 animate-spin" /> : <ArrowUp className="size-4" />}
          </span>
          <p className="text-sm font-medium">
            {isUploading
              ? `Uploading and preparing ${uploadingCount} PDF${uploadingCount === 1 ? '' : 's'}…`
              : 'Drop PDFs here, or click to browse'}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">PDFs · up to 50 MB each</p>
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,.pdf"
            multiple
            onChange={event => {
              const files = Array.from(event.target.files || [])
              if (files.length) void handleUpload(files)
            }}
            className="hidden"
            aria-label="Upload bank statements"
            disabled={isUploading}
          />
        </div>
      </div>

      <div className="mx-auto my-6 flex max-w-2xl items-center gap-3 text-[11px] uppercase tracking-[0.14em] text-muted-foreground">
        <span className="h-px flex-1 bg-border" />
        <span>or continue an existing chat</span>
        <span className="h-px flex-1 bg-border" />
      </div>

      <form
        onSubmit={handleConnectBatch}
        className="mx-auto flex max-w-2xl items-center gap-2 rounded-xl border border-border bg-card p-2 shadow-xs focus-within:border-foreground/20"
      >
        <Link2 className="ml-2 size-4 shrink-0 text-muted-foreground" />
        <input
          value={batchId}
          onChange={event => setBatchId(event.target.value)}
          placeholder="Enter an existing batch ID"
          aria-label="Existing batch ID"
          autoComplete="off"
          spellCheck={false}
          disabled={isConnecting || isUploading}
          className="h-9 min-w-0 flex-1 bg-transparent px-1 font-mono text-xs outline-none placeholder:font-sans placeholder:text-muted-foreground disabled:opacity-50"
        />
        <button
          type="submit"
          disabled={!batchId.trim() || isConnecting || isUploading}
          className="grid size-9 shrink-0 place-items-center rounded-lg bg-foreground text-background transition-opacity hover:opacity-80 disabled:cursor-not-allowed disabled:opacity-25"
          aria-label="Continue existing chat"
        >
          {isConnecting ? <Loader2 className="size-4 animate-spin" /> : <ArrowRight className="size-4" />}
        </button>
      </form>

      {error && (
        <div className="mx-auto mt-3 flex max-w-2xl items-center gap-2 rounded-lg bg-destructive/8 px-3 py-2 text-xs text-destructive">
          <AlertCircle className="size-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="mx-auto mt-8 grid max-w-2xl gap-3 text-left sm:grid-cols-3">
        <div className="flex gap-2.5 px-2 py-2">
          <Sparkles className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          <div><p className="text-xs font-medium">Transparent thinking</p><p className="mt-1 text-[11px] leading-4 text-muted-foreground">See each retrieval step.</p></div>
        </div>
        <div className="flex gap-2.5 px-2 py-2">
          <FileSearch className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          <div><p className="text-xs font-medium">Source grounded</p><p className="mt-1 text-[11px] leading-4 text-muted-foreground">Answers use your statement.</p></div>
        </div>
        <div className="flex gap-2.5 px-2 py-2">
          <LockKeyhole className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          <div><p className="text-xs font-medium">Private workspace</p><p className="mt-1 text-[11px] leading-4 text-muted-foreground">Your files stay contained.</p></div>
        </div>
      </div>
    </div>
  )
}
