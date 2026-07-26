'use client'

import { useEffect, useRef, useState } from 'react'
import {
  FileStack,
  Menu,
  PanelLeftClose,
  Plus,
  ShieldCheck,
  X,
} from 'lucide-react'
import { UploadArea } from '@/components/upload-area'
import { ChatInterface } from '@/components/chat-interface'
import { DocumentList, type Document } from '@/components/document-list'
import type { BatchResult } from '@/components/account-details'

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000/api/v1'
const WORKSPACE_STORAGE_KEY = 'ledger.batch-workspace.v1'

interface StoredWorkspace {
  version: 1
  selectedDoc: string | null
  documents: Array<Pick<Document, 'id' | 'name' | 'fileNames' | 'batchId'>>
}

function extractBatchId(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object') return null

  const record = payload as Record<string, any>
  const data = record.data && typeof record.data === 'object' ? record.data : null
  const candidates = [
    record.batch_id,
    record.batchId,
    record.id,
    record.batch?.id,
    data?.batch_id,
    data?.batchId,
    data?.id,
  ]

  return candidates.find(candidate => typeof candidate === 'string' && candidate.length > 0) || null
}

function normalizeStatus(status: unknown): Document['status'] {
  if (typeof status !== 'string') return 'processing'
  const normalized = status.toLowerCase()
  if (['ready', 'completed', 'complete', 'success', 'succeeded'].includes(normalized)) return 'ready'
  if (['error', 'failed', 'failure'].includes(normalized)) return 'error'
  return 'processing'
}

export default function Page() {
  const [documents, setDocuments] = useState<Document[]>([])
  const [selectedDoc, setSelectedDoc] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [storageReady, setStorageReady] = useState(false)
  const pollTimers = useRef<Record<string, number>>({})

  useEffect(() => () => {
    Object.values(pollTimers.current).forEach(timer => window.clearTimeout(timer))
    pollTimers.current = {}
  }, [])

  const stopPolling = (documentId: string) => {
    const timer = pollTimers.current[documentId]
    if (timer) window.clearTimeout(timer)
    delete pollTimers.current[documentId]
  }

  const fetchBatchResult = async (documentId: string, batchId: string) => {
    try {
      const response = await fetch(`${API_BASE_URL}/batches/${batchId}/result`)
      if (!response.ok) throw new Error(`Result request failed with ${response.status}`)
      const payload = await response.json()
      const result = (payload?.data && typeof payload.data === 'object' ? payload.data : payload) as BatchResult
      setDocuments(previous => previous.map(document =>
        document.id === documentId ? { ...document, status: 'ready', result } : document
      ))
    } catch (error) {
      console.error('Failed to fetch batch result:', error)
    }
  }

  const pollBatchStatus = async (documentId: string, batchId: string) => {
    try {
      const response = await fetch(`${API_BASE_URL}/batches/${batchId}`)
      if (!response.ok) throw new Error(`Batch status request failed with ${response.status}`)

      const payload = await response.json()
      const data = payload?.data && typeof payload.data === 'object' ? payload.data : null
      const batchStatus = data?.status ?? payload?.status ?? payload?.state
      const nextStatus = normalizeStatus(batchStatus)

      setDocuments(previous => previous.map(document =>
        document.id === documentId
          ? {
              ...document,
              status: nextStatus,
              error: nextStatus === 'error'
                ? (payload?.error || data?.error || 'Batch processing failed')
                : undefined,
            }
          : document
      ))

      if (nextStatus === 'ready') {
        stopPolling(documentId)
        void fetchBatchResult(documentId, batchId)
        return
      }
      if (nextStatus === 'error') {
        stopPolling(documentId)
        return
      }

      pollTimers.current[documentId] = window.setTimeout(
        () => void pollBatchStatus(documentId, batchId),
        2000
      )
    } catch (error) {
      setDocuments(previous => previous.map(document =>
        document.id === documentId
          ? {
              ...document,
              status: 'error',
              error: error instanceof Error ? error.message : 'Unable to reach backend',
            }
          : document
      ))
      stopPolling(documentId)
    }
  }

  useEffect(() => {
    try {
      const serialized = window.localStorage.getItem(WORKSPACE_STORAGE_KEY)
      if (!serialized) return

      const stored = JSON.parse(serialized) as Partial<StoredWorkspace>
      if (!Array.isArray(stored.documents)) return

      const restoredDocuments: Document[] = stored.documents
        .filter(document => (
          document
          && typeof document.id === 'string'
          && typeof document.name === 'string'
          && typeof document.batchId === 'string'
          && document.batchId.length > 0
        ))
        .map(document => ({
          id: document.id,
          name: document.name,
          fileNames: Array.isArray(document.fileNames)
            ? document.fileNames.filter(name => typeof name === 'string')
            : undefined,
          batchId: document.batchId,
          status: 'processing',
        }))

      setDocuments(restoredDocuments)
      setSelectedDoc(
        typeof stored.selectedDoc === 'string'
        && restoredDocuments.some(document => document.id === stored.selectedDoc)
          ? stored.selectedDoc
          : restoredDocuments[0]?.id ?? null
      )
      restoredDocuments.forEach(document => {
        if (document.batchId) void pollBatchStatus(document.id, document.batchId)
      })
    } catch (storageError) {
      console.error('Failed to restore saved batches:', storageError)
    } finally {
      setStorageReady(true)
    }
  }, [])

  useEffect(() => {
    if (!storageReady) return

    const storedDocuments = documents
      .filter(document => document.batchId)
      .map(({ id, name, fileNames, batchId }) => ({ id, name, fileNames, batchId }))
    const storedSelection = storedDocuments.some(document => document.id === selectedDoc)
      ? selectedDoc
      : null
    const workspace: StoredWorkspace = {
      version: 1,
      selectedDoc: storedSelection,
      documents: storedDocuments,
    }

    try {
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, JSON.stringify(workspace))
    } catch (storageError) {
      console.error('Failed to save batches:', storageError)
    }
  }, [documents, selectedDoc, storageReady])

  const handleDocumentUpload = async (files: File[]) => {
    const documentId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
    const documentName = files.length === 1 ? files[0].name : `${files.length} documents`
    setDocuments(previous => [{
      id: documentId,
      name: documentName,
      fileNames: files.map(file => file.name),
      status: 'uploading',
    }, ...previous])
    setSelectedDoc(documentId)
    setSidebarOpen(false)

    const formData = new FormData()
    files.forEach(file => formData.append('files', file))

    try {
      const response = await fetch(`${API_BASE_URL}/upload-docs`, { method: 'POST', body: formData })
      if (!response.ok) throw new Error(`Upload failed with ${response.status}`)

      const batchId = extractBatchId(await response.json())
      if (!batchId) throw new Error('Upload succeeded but no batch ID was returned')

      setDocuments(previous => previous.map(document =>
        document.id === documentId ? { ...document, batchId, status: 'processing' } : document
      ))
      void pollBatchStatus(documentId, batchId)
    } catch (error) {
      setDocuments(previous => previous.map(document =>
        document.id === documentId
          ? { ...document, status: 'error', error: error instanceof Error ? error.message : 'Upload failed' }
          : document
      ))
      throw error
    }
  }

  const handleExistingBatch = async (rawBatchId: string) => {
    const batchId = rawBatchId.trim()
    if (!batchId) throw new Error('Enter a batch ID to continue.')

    const existingDocument = documents.find(document => document.batchId === batchId)
    if (existingDocument) {
      setSelectedDoc(existingDocument.id)
      setSidebarOpen(false)
      return
    }

    const documentId = `batch-${batchId}`
    setDocuments(previous => [{
      id: documentId,
      name: `Batch ${batchId.slice(0, 8)}`,
      batchId,
      status: 'processing',
    }, ...previous])
    setSelectedDoc(documentId)
    setSidebarOpen(false)
    await pollBatchStatus(documentId, batchId)
  }

  const handleDeleteDocument = (id: string) => {
    stopPolling(id)
    setDocuments(previous => {
      const remaining = previous.filter(document => document.id !== id)
      if (selectedDoc === id) setSelectedDoc(remaining[0]?.id ?? null)
      return remaining
    })
  }

  const selectedDocument = documents.find(document => document.id === selectedDoc)

  return (
    <main className="h-dvh overflow-hidden bg-background text-foreground">
      <div className="flex h-full">
        {sidebarOpen && (
          <button
            className="fixed inset-0 z-30 bg-foreground/15 backdrop-blur-[2px] lg:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close documents panel"
          />
        )}

        <aside className={`fixed inset-y-0 left-0 z-40 flex w-[316px] flex-col border-r border-border bg-sidebar transition-transform duration-200 lg:static lg:translate-x-0 ${sidebarOpen ? 'translate-x-0' : '-translate-x-full'}`}>
          <div className="flex h-16 items-center justify-between px-4">
            <button
              onClick={() => setSelectedDoc(null)}
              className="flex items-center gap-2.5 rounded-lg px-1.5 py-1 text-left transition-colors hover:bg-muted"
            >
              <span className="grid size-8 place-items-center rounded-lg bg-foreground text-background shadow-sm">
                <FileStack className="size-4" />
              </span>
              <span>
                <span className="block text-sm font-semibold leading-none">Ledger</span>
                <span className="mt-1 block text-[11px] text-muted-foreground">Document intelligence</span>
              </span>
            </button>
            <button
              onClick={() => setSidebarOpen(false)}
              className="grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground lg:hidden"
              aria-label="Close sidebar"
            >
              <X className="size-4" />
            </button>
          </div>

          <div className="px-3 pb-3">
            <button
              onClick={() => { setSelectedDoc(null); setSidebarOpen(false) }}
              className="flex h-10 w-full items-center gap-2 rounded-lg border border-border bg-background px-3 text-sm font-medium shadow-xs transition-colors hover:bg-muted"
            >
              <Plus className="size-4" />
              New analysis
              <span className="ml-auto text-[10px] font-normal text-muted-foreground">PDFs</span>
            </button>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-3">
            <div className="flex items-center justify-between px-2 py-2">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Documents</p>
              <span className="text-[11px] tabular-nums text-muted-foreground">{documents.length}</span>
            </div>
            <div className="pb-4">
              {documents.length ? (
                <DocumentList
                  documents={documents}
                  selectedDoc={selectedDoc}
                  onSelect={id => { setSelectedDoc(id); setSidebarOpen(false) }}
                  onDelete={handleDeleteDocument}
                />
              ) : (
                <div className="mx-2 mt-2 rounded-lg border border-dashed border-border px-3 py-5 text-center text-xs leading-5 text-muted-foreground">
                  Your uploaded statements will appear here.
                </div>
              )}
            </div>
          </div>

          <div className="border-t border-border p-3">
            <div className="flex items-center gap-2 rounded-lg px-2 py-2 text-xs text-muted-foreground">
              <ShieldCheck className="size-4 text-emerald-600" />
              <span>Files stay in this workspace</span>
            </div>
          </div>
        </aside>

        <section className="flex min-w-0 flex-1 flex-col">
          <header className="flex h-14 shrink-0 items-center border-b border-border bg-background/85 px-4 backdrop-blur-xl lg:px-5">
            <button
              onClick={() => setSidebarOpen(true)}
              className="mr-2 grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground lg:hidden"
              aria-label="Open documents panel"
            >
              <Menu className="size-4" />
            </button>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">
                {selectedDocument ? selectedDocument.name.replace(/\.pdf$/i, '') : 'New analysis'}
              </p>
            </div>
            <div className="ml-auto hidden items-center gap-1.5 text-xs text-muted-foreground sm:flex">
              <PanelLeftClose className="size-3.5" />
              Analyze, verify, then answer
            </div>
          </header>

          {selectedDocument ? (
            <ChatInterface
              key={selectedDocument.batchId || selectedDocument.id}
              batchId={selectedDocument.batchId || ''}
              documentName={selectedDocument.name}
              status={selectedDocument.status || 'processing'}
              errorMessage={selectedDocument.error}
              result={selectedDocument.result}
              fileNames={selectedDocument.fileNames || [selectedDocument.name]}
            />
          ) : (
            <div className="min-h-0 flex-1 overflow-y-auto">
              <div className="mx-auto flex min-h-full w-full max-w-4xl items-center justify-center px-5 py-12 sm:px-8">
                <UploadArea
                  onUpload={handleDocumentUpload}
                  onConnectBatch={handleExistingBatch}
                />
              </div>
            </div>
          )}
        </section>
      </div>
    </main>
  )
}
