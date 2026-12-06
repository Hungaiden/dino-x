import React, { useEffect, useId } from 'react';
import { X } from 'lucide-react';

const Modal = ({
  open,
  onClose,
  title,
  titleIcon = null,
  maxWidthClass = 'max-w-md',
  children,
}) => {
  const titleId = useId();

  useEffect(() => {
    if (!open) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        onClose?.();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose?.();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={title ? titleId : undefined}
        className={`bg-white rounded-3xl ${maxWidthClass} w-full max-h-[90vh] overflow-y-auto p-6 space-y-4 shadow-2xl`}
      >
        {title && (
          <div className="flex items-center justify-between gap-3">
            <h3
              id={titleId}
              className="text-lg font-extrabold text-[#0d1c2e] flex items-center gap-2"
            >
              {titleIcon}
              {title}
            </h3>
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng hộp thoại"
              className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
            >
              <X size={20} />
            </button>
          </div>
        )}
        {children}
      </div>
    </div>
  );
};

export default Modal;
