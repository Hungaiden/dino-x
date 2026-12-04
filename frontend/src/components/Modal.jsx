import React, { useEffect } from 'react';
import { X } from 'lucide-react';

const Modal = ({
  open,
  onClose,
  title,
  maxWidthClass = 'max-w-md',
  children,
  headerClassName = '',
}) => {
  useEffect(() => {
    if (!open) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose?.();
      }
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={typeof title === 'string' ? title : 'Hộp thoại'}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose?.();
        }
      }}
      className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4"
    >
      <div
        className={`bg-white rounded-3xl ${maxWidthClass} w-full p-6 shadow-2xl max-h-[90vh] overflow-y-auto`}
      >
        {title && (
          <div className={`flex items-center justify-between gap-3 mb-4 ${headerClassName}`}>
            <h3 className="text-base font-extrabold text-[#0d1c2e]">{title}</h3>
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng hộp thoại"
              className="p-1.5 rounded-lg text-[#64748b] hover:text-[#0d1c2e] hover:bg-slate-100 transition-colors cursor-pointer"
            >
              <X size={18} />
            </button>
          </div>
        )}
        {children}
      </div>
    </div>
  );
};

export default Modal;
