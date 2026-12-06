import React, { useState } from 'react';
import { ImageOff } from 'lucide-react';

const SafeImage = ({
  src,
  alt = '',
  className = '',
  fallbackClassName = 'w-full h-full flex flex-col items-center justify-center gap-1 bg-slate-100 text-slate-400 text-xs font-medium',
  fallbackText = 'Không thể tải ảnh',
  fallbackIcon: FallbackIcon = ImageOff,
  fallbackIconClassName = 'opacity-70',
  iconSize = 18,
  loading,
}) => {
  const [failedSrc, setFailedSrc] = useState(null);
  const hasError = !src || failedSrc === src;

  if (hasError) {
    return (
      <div className={fallbackClassName} role="img" aria-label={alt || fallbackText}>
        <FallbackIcon size={iconSize} className={fallbackIconClassName} />
        {fallbackText && <span>{fallbackText}</span>}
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
