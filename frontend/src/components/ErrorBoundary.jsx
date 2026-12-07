import React from 'react';
import { AlertTriangle, Home, RefreshCw } from 'lucide-react';

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      errorMessage: error instanceof Error ? error.message : 'Lỗi hiển thị không mong muốn.',
    };
  }

  componentDidCatch(error, errorInfo) {
    console.error('ErrorBoundary caught render error:', error, errorInfo);
  }

  handleReload = () => {
    window.location.reload();
  };

  handleGoHome = () => {
    window.location.href = '/';
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-[#f8fafc] flex items-center justify-center px-4 py-12">
          <div className="max-w-md w-full bg-white rounded-3xl border border-slate-200 shadow-lg p-7 text-center space-y-4">
            <div className="w-12 h-12 mx-auto rounded-2xl bg-amber-50 text-amber-600 flex items-center justify-center">
              <AlertTriangle size={24} />
            </div>
            <div className="space-y-1.5">
              <h1 className="text-lg font-extrabold text-[#0d1c2e]">
                Rất tiếc, trang gặp sự cố hiển thị
              </h1>
              <p className="text-sm text-[#64748b]">
                Ứng dụng vừa gặp lỗi ngoài ý muốn. Bạn có thể tải lại trang hoặc quay về trang chủ
                để tiếp tục.
              </p>
            </div>
            <div className="flex items-center justify-center gap-3 pt-2">
              <button
                type="button"
                onClick={this.handleReload}
                className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0f766e] text-white text-sm font-bold hover:bg-[#0d5f58] transition-colors cursor-pointer"
              >
                <RefreshCw size={15} /> Tải lại trang
              </button>
              <button
                type="button"
                onClick={this.handleGoHome}
                className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border border-slate-200 bg-white text-[#3e4947] text-sm font-bold hover:bg-slate-50 transition-colors cursor-pointer"
              >
                <Home size={15} /> Về trang chủ
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export default ErrorBoundary;
