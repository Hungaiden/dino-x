import {
  Bell,
  CheckCircle2,
  Handshake,
  PackageCheck,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react';

export const getNotificationMeta = (type) => {
  switch (type) {
    case 'match_suggested':
      return {
        Icon: Sparkles,
        bg: 'bg-[#f0fdfa] text-[#0f766e]',
        label: 'Gợi ý AI mới',
      };
    case 'claim_received':
      return {
        Icon: Handshake,
        bg: 'bg-indigo-50 text-indigo-700',
        label: 'Yêu cầu xác nhận',
      };
    case 'match_confirmed':
      return {
        Icon: CheckCircle2,
        bg: 'bg-emerald-50 text-emerald-700',
        label: 'Mở khóa liên hệ',
      };
    case 'claim_rejected':
    case 'claim_closed_by_other':
      return {
        Icon: XCircle,
        bg: 'bg-rose-50 text-rose-700',
        label: 'Đã đóng / Từ chối',
      };
    case 'handover_resolved':
      return {
        Icon: PackageCheck,
        bg: 'bg-emerald-50 text-emerald-700',
        label: 'Trao trả thành công',
      };
    case 'post_moderated':
      return {
        Icon: ShieldAlert,
        bg: 'bg-amber-50 text-amber-700',
        label: 'Kiểm duyệt',
      };
    default:
      return {
        Icon: Bell,
        bg: 'bg-slate-100 text-slate-600',
        label: 'Thông báo',
      };
  }
};
