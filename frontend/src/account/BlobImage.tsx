import { useCallback, useState } from 'react'
import type { ReactNode } from 'react'

export default function BlobImage({ blob, alt, fallback, onError }: {
  blob: Blob; alt: string; fallback?: ReactNode; onError?: () => void
}) {
  const [failedBlob, setFailedBlob] = useState<Blob>()
  const attach = useCallback((image: HTMLImageElement | null) => {
    if (!image) return
    const url = URL.createObjectURL(blob)
    image.src = url
    return () => URL.revokeObjectURL(url)
  }, [blob])

  if (failedBlob === blob) return fallback
  return <img ref={attach} alt={alt} onError={() => {
    setFailedBlob(blob)
    onError?.()
  }} />
}
