import React, { useState } from 'react';
import { ImageOff } from 'lucide-react';

const SafeImage = ({
  src,
  alt = '',
  className = '',
  fallbackClassName = '',
  fallbackText = 'Ảnh không khả dụng',
  loading = 'lazy',
}) => {
  const [failedSrc, setFailedSrc] = useState(null);
  const showFallback = !src || failedSrc === src;

  if (showFallback) {
    return (
      <div
        className={`w-full h-full flex flex-col items-center justify-center gap-1.5 bg-slate-100 text-slate-400 text-xs font-medium p-3 text-center ${fallbackClassName}`}
      >
        <ImageOff size={18} className="opacity-70" />
        <span>{fallbackText}</span>
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={alt}
      loading={loading}
      onError={() => setFailedSrc(src)}
      className={className}
    />
  );
};

export default SafeImage;
