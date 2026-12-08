import React, { useEffect, useRef, useState } from 'react';
import {
  deleteKnowledgeDoc,
  getKnowledgeChunks,
  searchKnowledge,
  uploadKnowledgeFile,
} from '../api';
import type { KnowledgeDocument, KnowledgeSearchHit } from '../types';
import { formatRelativeTime } from '../utils';
import { MsIcon } from './BrandMark';

interface KnowledgeBaseViewProps {
  documents: KnowledgeDocument[];
  uploadTrigger?: number;
  onRefresh: () => Promise<void>;
}

export const KnowledgeBaseView: React.FC<KnowledgeBaseViewProps> = ({
  documents,
  uploadTrigger = 0,
  onRefresh,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    if (uploadTrigger > 0) {
      fileInputRef.current?.click();
    }
  }, [uploadTrigger]);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [query, setQuery] = useState('maximum invoice approval limit');
  const [hits, setHits] = useState<KnowledgeSearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [inspectDoc, setInspectDoc] = useState<{
    filename: string;
    chunks: Array<{ id: number; chunk_index: number; content: string }>;
  } | null>(null);

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setUploadError(null);
    setUploading(true);
    try {
      for (const file of Array.from(files)) {
        await uploadKnowledgeFile(file);
      }
      await onRefresh();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    try {
      const res = await searchKnowledge(query, 4);
      setHits(res.hits);
      setHasSearched(true);
    } finally {
      setSearching(false);
    }
  };

  const handleInspect = async (doc: KnowledgeDocument) => {
    const chunks = await getKnowledgeChunks(doc.id);
    setInspectDoc({ filename: doc.filename, chunks });
  };

  return (
    <div className="max-w-[1200px] w-full mx-auto p-page-pad grid grid-cols-1 lg:grid-cols-5 gap-section-gap items-start">
      {/* Hidden input triggered by dropzone or header button */}
      <input
        ref={fileInputRef}
        type="file"
        multiple
        accept=".pdf,.docx,.xlsx,.xlsm,.csv,.md,.txt,.png,.jpg,.jpeg"
        className="hidden"
        onChange={(e) => void handleUploadFiles(e.target.files)}
      />

      {/* Left Column (60% — Indexed Documents) */}
      <section aria-label="Indexed documents" className="lg:col-span-3 flex flex-col gap-4">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            void handleUploadFiles(e.dataTransfer.files);
          }}
          onClick={() => fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') fileInputRef.current?.click();
          }}
          className="cursor-pointer rounded-md border border-dashed border-border-strong bg-surface/60 hover:bg-surface px-4 py-3 flex items-center justify-between gap-3 transition-colors duration-state-change"
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <MsIcon name="upload_file" className="text-[17px] text-text-secondary" />
            <span className="font-body text-body text-text-secondary">
              {uploading ? (
                'Indexing & running chunker / Vision OCR...'
              ) : (
                <>
                  Drop <span className="font-mono text-mono text-text-primary">.pdf</span>,{' '}
                  <span className="font-mono text-mono text-text-primary">.docx</span>,{' '}
                  <span className="font-mono text-mono text-text-primary">.xlsx</span>,{' '}
                  <span className="font-mono text-mono text-text-primary">.md</span>, or scanned{' '}
                  <span className="font-mono text-mono text-text-primary">.png</span> (Vision OCR)
                </>
              )}
            </span>
          </div>
          <span className="font-label text-label-sm text-accent shrink-0">Browse</span>
        </div>

        {uploadError && <p className="font-label text-label-sm text-danger">{uploadError}</p>}

        <div className="w-full bg-surface border border-border rounded-md overflow-hidden">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-surface-subtle/50">
                <th scope="col" className="px-4 py-2.5">
                  <span className="font-label text-label-sm text-text-secondary">Document</span>
                </th>
                <th scope="col" className="px-4 py-2.5">
                  <span className="font-label text-label-sm text-text-secondary">Parser</span>
                </th>
                <th scope="col" className="px-4 py-2.5 text-right">
                  <span className="font-label text-label-sm text-text-secondary">Chunks</span>
                </th>
                <th scope="col" className="px-4 py-2.5 text-right">
                  <span className="font-label text-label-sm text-text-secondary">Updated</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {documents.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center font-body text-body text-text-secondary">
                    No documents indexed yet. Drop a policy file above to build Hybrid RRF chunks.
                  </td>
                </tr>
              ) : (
                documents.map((doc) => (
                  <tr
                    key={doc.id}
                    onClick={() => void handleInspect(doc)}
                    className="group h-12 cursor-pointer hover:bg-surface-subtle transition-colors duration-state-change"
                  >
                    <td className="px-4 py-3">
                      <span className="font-body text-body text-text-primary">{doc.filename}</span>
                    </td>
                    <td className="px-4 py-3">
                      <span className="font-mono text-mono text-text-secondary bg-canvas border border-border rounded-sm px-2 py-0.5">
                        {doc.parser}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <span className="font-mono text-mono tabular-nums text-text-primary">
                        {doc.chunk_count}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center justify-end gap-2">
                        <span className="font-mono text-mono tabular-nums text-text-secondary group-hover:hidden">
                          {formatRelativeTime(doc.updated_at)}
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void deleteKnowledgeDoc(doc.id).then(onRefresh);
                          }}
                          className="hidden group-hover:inline-flex font-label text-label-sm text-danger hover:underline"
                        >
                          Remove
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Right Column (40% — Hybrid RRF Search Tester) */}
      <section aria-label="Retrieval search test" className="lg:col-span-2 flex flex-col gap-4">
        <form onSubmit={(e) => void handleSearch(e)} className="flex gap-2">
          <label className="relative flex items-center flex-1">
            <MsIcon
              name="search"
              className="text-[16px] text-text-secondary absolute left-3 pointer-events-none"
            />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Test Hybrid FTS5 + BM25 query..."
              aria-label="Test retrieval query"
              className="w-full rounded-sm bg-surface border border-border focus:border-border-strong focus:outline-none font-body text-body text-text-primary placeholder:text-text-secondary pl-9 pr-3 py-2 transition-colors duration-state-change"
            />
          </label>
          <button
            type="submit"
            disabled={searching || !query.trim()}
            className="rounded-sm bg-surface hover:bg-surface-subtle border border-border hover:border-border-strong px-3 py-2 font-label text-label-sm text-text-primary shrink-0"
          >
            {searching ? '...' : 'Test'}
          </button>
        </form>

        <div className="flex flex-col gap-3">
          {!hasSearched ? (
            <div className="bg-surface border border-border rounded-md p-4">
              <p className="font-body text-body text-text-secondary">
                Press Test to evaluate live Hybrid FTS5 + BM25 Reciprocal Rank Fusion scoring across
                your uploaded SOPs.
              </p>
            </div>
          ) : hits.length === 0 ? (
            <div className="bg-surface border border-border rounded-md p-4">
              <p className="font-body text-body text-text-secondary">
                No matching chunks found for that query.
              </p>
            </div>
          ) : (
            hits.map((hit) => (
              <article
                key={hit.chunk_id}
                className="bg-surface border border-border rounded-md p-4 flex flex-col gap-3"
              >
                <p className="font-body text-body text-text-primary whitespace-pre-wrap">
                  {hit.content}
                </p>
                <footer className="pt-2.5 border-t border-border flex items-center justify-between gap-2">
                  <span className="font-mono text-mono text-text-secondary truncate">
                    {hit.filename} · #{hit.chunk_index}
                  </span>
                  <span className="font-mono text-mono tabular-nums text-success shrink-0">
                    RRF {hit.rrf_score.toFixed(2)}
                  </span>
                </footer>
              </article>
            ))
          )}
        </div>
      </section>

      {/* Chunk Inspector Modal */}
      {inspectDoc && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 px-4"
          onClick={() => setInspectDoc(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-2xl max-h-[80vh] bg-surface border border-border-strong rounded-md flex flex-col overflow-hidden"
          >
            <header className="px-5 py-3 border-b border-border flex items-center justify-between">
              <span className="font-title text-card-title text-text-primary">
                {inspectDoc.filename} · Chunks
              </span>
              <button
                type="button"
                onClick={() => setInspectDoc(null)}
                className="text-text-secondary hover:text-text-primary"
              >
                <MsIcon name="close" className="text-[18px]" />
              </button>
            </header>
            <div className="p-5 overflow-y-auto flex flex-col gap-3">
              {inspectDoc.chunks.map((c) => (
                <div key={c.id} className="rounded-sm bg-canvas border border-border p-3 flex flex-col gap-1">
                  <span className="font-mono text-mono text-text-secondary">
                    Chunk #{c.chunk_index}
                  </span>
                  <p className="font-body text-body text-text-primary whitespace-pre-wrap">
                    {c.content}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
