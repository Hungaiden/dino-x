import React from 'react';

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      errorMessage: error?.message || 'Đã xảy ra lỗi giao diện ngoài ý muốn.',
    };
  }

  componentDidCatch(error, info) {
    console.error('Uncaught UI error:', error, info);
  }

  handleReload = () => {
    this.setState({ hasError: false, errorMessage: '' });
    window.location.href = '/';
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-[#f8fafc] flex items-center justify-center px-4">
          <div className="max-w-md w-full bg-white rounded-3xl border border-slate-200 p-8 text-center shadow-sm space-y-4">
            <h1 className="text-xl font-extrabold text-[#0d1c2e]">Đã xảy ra sự cố hiển thị</h1>
            <p className="text-sm text-[#64748b] leading-relaxed">
              {this.state.errorMessage || 'Ứng dụng gặp lỗi tạm thời. Vui lòng tải lại trang.'}
            </p>
            <button
              type="button"
              onClick={this.handleReload}
              className="px-5 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-sm font-bold cursor-pointer"
            >
              Tải lại trang chủ
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export default ErrorBoundary;
