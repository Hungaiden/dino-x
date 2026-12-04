export const formatShortCode = (id) => {
  if (!id) return '#TL-00000';
  return `#TL-${String(id).replace(/-/g, '').slice(0, 5).toUpperCase()}`;
};

export const formatRelativeTime = (isoDate) => {
  if (!isoDate) return '';
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return '';
  const diffMs = Date.now() - date.getTime();
  const mins = Math.max(0, Math.floor(diffMs / 60000));
  if (mins < 1) return 'Vừa xong';
  if (mins < 60) return `${mins} phút trước`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} giờ trước`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days} ngày trước`;
  return date.toLocaleDateString('vi-VN');
};

export const formatDateTime = (isoDate) => {
  if (!isoDate) return 'Chưa cập nhật';
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return 'Chưa cập nhật';
  return date.toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
};

export const formatShortDate = (dateStr) => {
  if (!dateStr) return '';
  const parts = String(dateStr).split('-');
  if (parts.length === 3) {
    return `${parts[2]}/${parts[1]}`;
  }
  const date = new Date(dateStr);
  if (Number.isNaN(date.getTime())) return String(dateStr);
  return date.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' });
};

export const formatPercent = (score) => {
  if (score === null || score === undefined) return '—';
  return `${Math.round(Number(score) * 100)}%`;
};

export const REPORT_REASON_LABELS = {
  pii_exposure: 'Lộ thông tin giấy tờ / CCCD',
  spam: 'Tin rác / Quảng cáo',
  false_info: 'Thông tin sai sự thật',
  inappropriate: 'Nội dung không phù hợp',
  other: 'Lý do khác',
};

export const POST_STATUS_LABELS = {
  active: 'Đang tìm kiếm',
  resolved: 'Đã trao trả xong',
  closed: 'Đã ẩn / Đóng tin',
};

export const CARD_TYPE_LABELS = {
  cccd: 'CCCD / CMND',
  student_card: 'Thẻ sinh viên',
  bank_card: 'Thẻ ngân hàng',
  driver_license: 'Giấy phép lái xe',
  other_card: 'Thẻ / Giấy tờ',
};

export const OCR_STATUS_LABELS = {
  exact_match: 'Trùng định danh thẻ',
  name_match: 'Trùng họ tên chủ thẻ',
  org_match: 'Trùng 4 số cuối thẻ',
  identity_conflict: 'Khác chủ thẻ',
  neutral: 'Không áp dụng OCR',
};
