# TÀI LIỆU NGHIỆP VỤ META VISION TIMEDESK

**Phiên bản:** 1.0

**Ngày cập nhật:** 01/12/2026

**Phạm vi:** Ứng dụng desktop Windows quản lý chấm công, phép, WFH và báo cáo nhân sự

**Đơn vị sử dụng:** Meta Vision

**Múi giờ nghiệp vụ:** Việt Nam (UTC+7)

---

## 1. Mục đích tài liệu

Tài liệu này là nguồn mô tả nghiệp vụ thống nhất cho HR, quản lý, BA, lập trình viên và kiểm thử viên. Nội dung bao gồm phạm vi sản phẩm, dữ liệu đầu vào, quy tắc tính công, quyền lợi, lịch công, quy trình thao tác, cấu trúc dữ liệu, đầu ra báo cáo và tiêu chí nghiệm thu.

Khi nội dung tài liệu khác với file chính sách nghiệp vụ đã được công ty phê duyệt, chính sách có ngày hiệu lực mới hơn là nguồn ưu tiên. Mọi thay đổi quy tắc phải được ghi phiên bản trước khi áp dụng cho kỳ công mới.

## 2. Bối cảnh và mục tiêu

TimeDesk thay thế quá trình tổng hợp thủ công từ nhiều file Excel bằng một ứng dụng chạy cục bộ, có khả năng:

- Nhập dữ liệu máy chấm công và master data nhân sự.
- Lưu nhiều lần nhập, nhiều nhân viên và nhiều kỳ vào SQLite.
- Tính công theo phút, phép, WFH, lịch chung và quyền lợi cá nhân.
- Phát hiện dữ liệu thiếu, sai hoặc xung đột để HR đối soát.
- Cho phép sửa/xóa điều chỉnh có lịch sử audit.
- Xuất Excel hai sheet và PDF một trang cho mỗi nhân viên.
- Không sửa file nguồn và không phụ thuộc máy chủ hoặc Internet.

## 3. Phạm vi

### 3.1. Trong phạm vi

1. Quản lý kỳ công theo tháng và năm.
2. Nhập file chấm công `.xlsx` nhiều lần trong cùng kỳ.
3. Nhập master data nhân sự độc lập.
4. Quản lý hồ sơ nhân viên, chế độ 7 giờ và trạng thái làm việc.
5. Quản lý lịch công ty, ngày lễ và điều chỉnh cá nhân.
6. Ghi nhận đơn nghỉ/WFH; đơn được chấp thuận ngay khi tạo.
7. Điều chỉnh trực tiếp số dư phép và WFH theo nhân viên/năm.
8. Tính giờ làm, ngày công, đi muộn, về sớm, phép và WFH.
9. Đối soát ngoại lệ trước khi chốt kỳ.
10. Chốt, mở lại kỳ có phiên bản và audit.
11. Xuất Excel, PDF và báo cáo tổng hợp công ty.
12. Backup/khôi phục cơ sở dữ liệu cục bộ.

### 3.2. Ngoài phạm vi hiện tại

- Xin ra ngoài trong giờ và làm bù.
- Một phân hệ “tài khoản quyền lợi theo năm” độc lập có quy trình kế toán quyền lợi đầy đủ; hệ thống hiện chỉ hỗ trợ số dư, phát sinh sử dụng và điều chỉnh thủ công cần thiết cho tính công.
- Tài khoản đăng nhập, phân quyền nhiều cấp và phê duyệt qua mạng.
- Đồng bộ cloud, API máy chấm công hoặc HRM bên ngoài.
- Ca qua đêm và ca xoay nhiều khung giờ.
- Tự động hợp nhất nhiều lượt quét trong một ngày ngoài quy tắc lấy giờ vào/ra đã cấu hình.

## 4. Vai trò nghiệp vụ

| Vai trò | Trách nhiệm |
|---|---|
| HR vận hành | Chọn kỳ, nhập file, cập nhật hồ sơ, tạo đơn/điều chỉnh, đối soát và xuất báo cáo |
| HR quản trị | Cấu hình lịch chung, chỉnh số dư, chốt/mở lại kỳ, backup và kiểm tra audit |
| Quản lý | Cung cấp/xác nhận dữ liệu WFH, nghỉ và ngoại lệ ngoài hệ thống |
| Nhân viên | Cung cấp minh chứng, kế hoạch/kết quả WFH và phản hồi sai lệch |
| Kế toán/ban lãnh đạo | Nhận Excel/PDF đã chốt để dùng cho lương và quản trị |

Ứng dụng hiện chạy offline trên máy HR, vì vậy “người thao tác” trong audit là định danh cục bộ, chưa phải tài khoản xác thực tập trung.

## 5. Nguồn dữ liệu

### 5.1. File chấm công

Định dạng mặc định:

| Cột | Nội dung | Bắt buộc | Ví dụ |
|---|---|---:|---|
| A | Mã nhân viên | Có | `00012` |
| B | Họ và tên | Có | Nguyễn Thanh Bình |
| C | Ngày | Có | `29/10/2026` |
| D | Thứ | Không | Năm |
| E | Giờ vào | Tùy ngày | `08:10` |
| F | Giờ ra | Tùy ngày | `11:00` |

Yêu cầu:

- Mã nhân viên được lưu dạng text để giữ số 0 đầu.
- Ngày hỗ trợ Excel date, `DD/MM/YYYY` và `YYYY-MM-DD`.
- Giờ hỗ trợ Excel time, `HH:mm` và `HH:mm:ss`.
- Kỳ trong file phải trùng kỳ HR đã chọn.
- File nguồn chỉ đọc; hash, tên file và lần nhập được lưu để truy nguyên.
- Có thể nhập nhiều file trong cùng kỳ. Dữ liệu người đã nhập trước không bị mất khi chuyển sang file khác.
- Bản ghi trùng chính xác nhân viên/ngày không được cộng hai lần; bản mới nhất trên cùng khóa được dùng trong phiên tổng hợp và ngoại lệ phải được kiểm tra.

### 5.2. Master data nhân sự

Các trường chính:

- Mã ID chấm công.
- Họ và tên.
- Giới tính.
- Ngày bắt đầu vào công ty.
- Ngày bắt đầu hợp đồng lao động.
- Phòng ban, chức vụ, loại hợp đồng, quản lý (nếu có).
- Tình trạng nuôi con nhỏ và khoảng hiệu lực chế độ.
- Trạng thái làm việc.

Master data là nguồn chuẩn về danh tính. Nếu file chấm công vô tình đưa cùng tên đã chuẩn hóa với mã khác và chỉ có một hồ sơ master tương ứng, hệ thống ánh xạ về mã master để tránh nhân viên trùng. Dữ liệu nguồn cũ vẫn được giữ để audit.

### 5.3. Dữ liệu điều chỉnh

- Đơn nghỉ/WFH và minh chứng.
- Điều chỉnh lịch công theo ngày.
- Số dư phép/WFH do HR nhập.
- Ngày lễ và sự kiện lịch công ty.
- Quyền lợi cá nhân có ngày hiệu lực.

## 6. Quản lý kỳ công

1. Khi mở ứng dụng, hệ thống không tự chọn kỳ công.
2. HR chọn tháng và năm trước khi nhập file.
3. Hệ thống tính số ngày công chuẩn từ ngày làm việc trong lịch, loại trừ thứ Bảy, Chủ nhật và ngày lễ cấu hình; HR có thể dùng giá trị kỳ đã xác nhận.
4. Trạng thái kỳ gồm mở, đã tính và đã chốt.
5. Kỳ đã chốt không cho tạo/xóa điều chỉnh, tạo đơn hoặc tính lại.
6. Mở lại kỳ tạo lịch sử phiên bản và bắt buộc có lý do.
7. Mỗi lần tính lưu snapshot quy tắc, nguồn, kết quả ngày và kết quả tháng.

## 7. Quy tắc thời gian làm việc

### 7.1. Ca chuẩn

- Buổi sáng: 09:00–12:00.
- Nghỉ trưa: 12:00–13:15.
- Buổi chiều: 13:15–18:15.
- Chuẩn thông thường: 480 phút/ngày.
- Nhân viên có quyền lợi nuôi con nhỏ còn hiệu lực: 420 phút/ngày.

### 7.2. Làm tròn block time

- Check-in: làm tròn **lên** mốc chia hết cho 5 phút.
- Check-out: làm tròn **xuống** mốc chia hết cho 5 phút.
- Ví dụ: 08:23 → 08:25; 18:03 → 18:00.
- Đi muộn và về sớm dùng giờ gốc để không làm sai số phút vi phạm.

### 7.3. Giờ công

```text
Phút làm thực tế
= khoảng thời gian từ block check-in đến block check-out
- phần giao với giờ nghỉ trưa 12:00–13:15
```

Chỉ trừ đúng phần giao với giờ nghỉ trưa. Ca chỉ làm buổi sáng hoặc buổi chiều không bị trừ cả 75 phút.

```text
Ngày công từ chấm công = phút làm thực tế / phút chuẩn cá nhân
```

Engine giữ độ chính xác `Decimal`. UI, Excel và PDF hiển thị hai chữ số thập phân, làm tròn `ROUND_HALF_UP`.

### 7.4. Đi muộn và về sớm

- Đi muộn: số phút check-in gốc sau 09:00.
- Mốc sau 09:30 được lưu riêng phục vụ khấu trừ/báo cáo.
- Về sớm thông thường: số phút check-out gốc trước 16:00; đúng 16:00 không vi phạm.
- Một ngày chỉ tính tối đa một lần đi muộn.
- 0–3 lần đi muộn trong tháng: thưởng chuyên cần 300.000đ.
- Từ lần thứ 4: thưởng chuyên cần bằng 0đ.
- Công chốt không vượt công chuẩn kỳ và áp dụng phần khấu trừ theo chính sách workbook mới.

## 8. Phép năm

1. Hạn mức cơ bản: 12 ngày/năm.
2. Bắt đầu mỗi tháng đủ điều kiện phát sinh 1 ngày phép, cộng dồn trong năm và không ứng trước.
3. Ký hợp đồng trước ngày 15: tính phép từ tháng đó; từ ngày 15: tính từ tháng sau.
4. Mỗi đủ 5 năm làm việc được cộng 1 ngày hạn mức năm.
5. Nghỉ phép trong số dư được tính công theo tỷ lệ 1,00 hoặc 0,50.
6. Nếu chỉ còn 0,50 ngày, tối đa 0,50 công phép được tính.
7. Phần nghỉ vượt số dư không tính công và tạo cảnh báo.
8. HR được chỉnh số dư áp dụng theo nhân viên/năm; thao tác được audit.

## 9. WFH

1. WFH hợp lệ được tính công như thời gian làm việc theo tỷ lệ đăng ký.
2. Hạn mức theo workbook chính sách mới: tối đa 3 ngày/tháng và 12 ngày/năm.
3. WFH cả ngày hợp lệ, còn số dư: 1,00 công.
4. WFH nửa ngày hợp lệ, còn số dư: 0,50 công cộng với công chấm thực tế của nửa ngày còn lại.
5. Vượt số dư/hạn mức: phần vượt không tính công và tạo cảnh báo.
6. Đơn WFH yêu cầu kế hoạch công việc, kết quả cuối ngày và minh chứng check-in/check-out hoặc giấy tờ.
7. HR được chỉnh số dư WFH áp dụng theo nhân viên/năm; thao tác được audit.

## 10. Quy tắc ca hỗn hợp nửa ngày

### 10.1. Làm buổi sáng, WFH/nghỉ buổi chiều

- Phần làm tại văn phòng kết thúc tại 12:00.
- Phút làm thực tế lấy từ block check-in đến tối đa 12:00.
- Về trước 12:00 tính về sớm so với 12:00.
- Công ngày = phút làm buổi sáng / phút chuẩn + 0,50 quyền lợi hợp lệ.

Ví dụ 08:10–11:00, WFH chiều, chuẩn 480 phút:

- Giờ công thực tế: 170 phút = 2,83 giờ.
- Về sớm: 60 phút.
- Ngày công hiển thị: `170/480 + 0,50 = 0,85`.

### 10.2. WFH/nghỉ buổi sáng, làm buổi chiều

- Phần làm tại văn phòng bắt đầu tại 13:15.
- Đi muộn tính sau 13:15.
- Về sớm tính so với 18:15.
- Công ngày = phút làm buổi chiều / phút chuẩn + 0,50 quyền lợi hợp lệ.

### 10.3. Chấm công sai buổi

Nếu đã khai WFH/nghỉ buổi sáng nhưng giờ vào/ra lại nằm hoàn toàn trong buổi sáng, hoặc ngược lại với buổi chiều:

- Không suy diễn giờ làm sang buổi còn lại.
- Không tạo phút đi muộn/về sớm giả (ví dụ 435 phút).
- Giờ công thực tế của punch sai buổi bằng 0.
- Chỉ tính phần quyền lợi còn hợp lệ.
- Tạo lỗi `partial_day_punch_wrong_period` để HR sửa dữ liệu hoặc điều chỉnh buổi.

## 11. Các loại nghỉ và đơn nhân sự

| Loại | Nguồn chi trả/trạng thái công | Cách tính chính |
|---|---|---|
| Nghỉ phép | Công ty/phép | Tính công trong số dư |
| WFH | Công ty/WFH | Tính công trong số dư và hạn mức |
| Việc riêng hưởng lương | Công ty | Tính công theo thời lượng hợp lệ |
| Kết hôn | Công ty | Tối đa 3 ngày |
| Con kết hôn | Công ty | Tối đa 1 ngày |
| Tang gia | Công ty | Tối đa 3 ngày |
| Nghỉ ốm/chăm con ốm | BHXH | Không tính công công ty |
| Thai sản/khám thai | BHXH | Không tính công công ty |
| Nghỉ không lương | Không lương | Không tính công |
| Về sớm hợp lệ cho lao động nữ | Quyền lợi theo ngày | Chỉ áp dụng ngày được xác nhận |
| Phúc lợi công ty | Theo cấu hình | Áp dụng theo chính sách cụ thể |

Quy trình hiện tại:

1. HR chọn nhân viên và tạo đơn.
2. Hệ thống kiểm tra ngày, thời lượng, hạn mức và trường bắt buộc.
3. Đơn được chấp thuận ngay khi tạo, không có nút duyệt/từ chối.
4. Đơn hợp lệ tự chuyển thành điều chỉnh phục vụ tính công.
5. Kỳ đã chốt không cho tạo hoặc thay đổi đơn.

## 12. Lịch công và ngày lễ

### 12.1. Nguyên tắc hiển thị

- Lịch chưa có dữ liệu không tự tô trạng thái chấm công.
- Ngày lễ đã cấu hình được tô màu nhưng không chèn tên dài vào ô ngày; tên hiển thị qua tooltip/chi tiết.
- Trạng thái dùng badge/màu: đi làm, WFH, nghỉ phép, nghỉ không lương, ngày lễ và cần xử lý.
- Tên nhân viên trong dropdown/list phải đủ rộng; tooltip hỗ trợ tên dài.

### 12.2. Danh mục ngày lễ

- Tết Dương lịch: 01/01.
- Tết Nguyên đán: 05 ngày theo quyết định hằng năm.
- Giỗ Tổ Hùng Vương: 10/03 Âm lịch.
- Ngày Chiến thắng: 30/04.
- Ngày Quốc tế Lao động: 01/05.
- Quốc khánh: 02/09 và một ngày liền kề trước hoặc sau.
- Ngày Văn hóa Việt Nam: 24/11, áp dụng từ năm 2026.

Ngày âm lịch và ngày do cơ quan có thẩm quyền công bố hằng năm phải do HR cấu hình; hệ thống không tự đoán.

### 12.3. Sửa và xóa điều chỉnh

- HR chọn nhân viên và ngày cụ thể.
- Có thể lưu thay đổi trạng thái, thời lượng và ghi chú.
- Có thể xóa điều chỉnh để khôi phục dữ liệu gốc.
- Mỗi lần sửa tạo revision; xóa là soft-delete.
- Mọi thao tác lưu trước/sau, lý do, người thao tác và thời điểm UTC+7.

## 13. Đối soát ngoại lệ

Các nhóm ngoại lệ chính:

- Thiếu giờ vào hoặc giờ ra.
- Giờ ra không sau giờ vào.
- Bản ghi trùng nhân viên/ngày.
- File sai kỳ đã chọn.
- WFH/phép cả ngày nhưng vẫn có punch.
- WFH/phép nửa ngày thiếu punch của buổi còn lại.
- Punch nằm sai buổi điều chỉnh.
- Hết hoặc thiếu số dư phép/WFH.
- Vượt hạn mức tháng/năm.
- Thiếu kế hoạch, kết quả hoặc minh chứng WFH.
- Chưa đủ dữ liệu lịch sử/opening balance.
- Kỳ đã chốt nhưng có yêu cầu thay đổi.

Ngoại lệ có trạng thái mở, xác nhận, đã xử lý hoặc bỏ qua. Các lỗi nghiêm trọng phải được xử lý trước khi chốt/xuất chính thức.

## 14. Quản lý nhân viên

Màn hình nhân viên gồm:

- Danh sách có tìm kiếm theo mã/tên, phòng ban và trạng thái.
- Hồ sơ tổng quan.
- Chấm công theo tháng.
- Phép và WFH, gồm ô điều chỉnh số dư.
- Quyền lợi có thời gian hiệu lực.
- Tổng hợp năm.
- Lịch sử audit.

Danh sách chỉ hiển thị một hồ sơ khi master data xác định một nhân viên chuẩn. Không tự gộp hai người thật chỉ vì tên gần giống; việc ánh xạ chỉ thực hiện khi tên chuẩn hóa khớp chính xác và có duy nhất một hồ sơ master.

## 15. Báo cáo đầu ra

### 15.1. Excel cá nhân

Workbook có đúng hai sheet tiếng Việt có dấu:

1. **Chi tiết vào ra**: từng ngày, giờ gốc, block time, giờ công, ngày công, trạng thái, muộn/sớm, quyền lợi và ghi chú.
2. **Tổng hợp**: công chuẩn, công thực tế/chốt, thưởng, phép/WFH, khấu trừ và lũy kế.

Yêu cầu trình bày:

- Số liệu công hiển thị hai chữ số thập phân.
- Text căn chỉnh và có khoảng đệm, không sát viền.
- Header cố định, độ rộng cột hợp lý, tên dài không bị cắt khó hiểu.
- Không ghi đè file đã tồn tại.

### 15.2. PDF cá nhân

- Gói gọn một trang, kể cả tháng 31 ngày.
- Có tổng quan và chi tiết từng ngày.
- Dùng font hỗ trợ tiếng Việt.

### 15.3. Báo cáo tổng hợp công ty

- Tổng hợp tất cả nhân viên của kỳ.
- Sử dụng lần tính hoàn tất mới nhất của từng nhân viên, không chỉ lần import cuối cùng toàn công ty.
- Có danh sách đơn, quyền lợi và ngoại lệ liên quan.

### 15.4. Preview

Màn hình xuất hiển thị trước phạm vi, kỳ, số nhân viên, số bản ghi và bảng mẫu trước khi tạo file. HR có thể chọn nhân viên hiện tại hoặc toàn công ty tùy loại báo cáo.

## 16. Cơ sở dữ liệu và truy nguyên

SQLite nằm tại:

```text
%LOCALAPPDATA%\MetaVision\TimeDesk\timedesk.db
```

Các lớp dữ liệu:

```text
File nguồn → Lần nhập → Dữ liệu chấm công gốc
                         ↓
Master + lịch + đơn + điều chỉnh + số dư
                         ↓
Lần tính → Kết quả ngày → Tổng hợp tháng → File xuất
                         ↘ Ngoại lệ       ↘ Snapshot kỳ
```

Nguyên tắc:

- Dữ liệu nguồn bất biến.
- Kết quả có thể tính lại mà không nhân đôi nguồn.
- Mỗi nhân viên có thể có lần import/tính mới nhất riêng trong cùng kỳ.
- Decimal lưu dạng chuỗi để tránh sai số số thực.
- Thời gian audit lưu với offset `+07:00`.
- SQLite dùng transaction, WAL và index theo kỳ/nhân viên/ngày.
- Quy mô nội bộ vài năm dữ liệu không gây chậm đáng kể vì UI chỉ truy vấn đúng phạm vi đang xem.

## 17. Yêu cầu phi chức năng

| Nhóm | Yêu cầu |
|---|---|
| Nền tảng | Windows 10/11 x64, đóng gói một file `.exe` |
| Hoạt động | Offline, không cần server hay Internet |
| Hiệu năng | Thao tác kỳ nội bộ thông thường phản hồi trong vài giây |
| Chính xác | Tính bằng phút nguyên và Decimal; hiển thị hai chữ số |
| An toàn | Không sửa file nguồn, không tự ghi đè báo cáo |
| Riêng tư | Dữ liệu nằm cục bộ; nội dung y tế nhạy cảm được hạn chế hiển thị |
| Truy nguyên | Audit trước/sau, hash file nguồn và output |
| Khả dụng | Popup rõ ràng cho thành công, lỗi và cảnh báo; không dùng hộp thoại nền đen |
| Giao diện | Pastel hài hòa, không overflow, hỗ trợ tên dài và scaling Windows phổ biến |
| Khôi phục | Cho phép backup/restore database và mở lại kỳ có lý do |

## 18. Luồng vận hành chuẩn

1. HR mở ứng dụng và chọn kỳ.
2. Kiểm tra/nhập master data.
3. Nhập một hoặc nhiều file chấm công.
4. Hệ thống preview và kiểm tra kỳ/định dạng.
5. Chạy tính công.
6. Kiểm tra lịch công và danh sách ngoại lệ.
7. Tạo đơn hoặc sửa/xóa điều chỉnh khi cần.
8. Điều chỉnh số dư phép/WFH nếu có căn cứ.
9. Tính lại và đối soát.
10. Chốt kỳ.
11. Preview báo cáo.
12. Xuất Excel/PDF hoặc báo cáo công ty.
13. Backup database theo quy trình nội bộ.

## 19. Tiêu chí nghiệm thu trọng yếu

1. Nhập liên tiếp hai file khác nhân viên trong cùng kỳ, cả hai vẫn xuất hiện và có lịch riêng.
2. Master có `00012 - Nguyễn Thanh Bình`, file chấm công có cùng tên/mã sai: UI không tạo hồ sơ trùng khi ánh xạ là duy nhất.
3. 09:00–18:15 cho chuẩn 480 phút tạo 1,00 công.
4. 09:00–16:00 tạo 345 phút và 0,72 công; không bị tính về sớm trước 16:00.
5. 08:10–11:00 + WFH chiều tạo 2,83 giờ, 0,85 công và 60 phút về sớm.
6. WFH sáng nhưng punch 08:10–11:00 tạo lỗi sai buổi, 0 phút về sớm và không tạo 435 phút giả.
7. WFH đủ số dư tính 1,00 công; hết số dư không tính phần vượt.
8. Phép còn 0,50 ngày chỉ tính tối đa 0,50 công phép.
9. Tạo đơn hợp lệ chuyển ngay sang Đã duyệt/áp dụng, không cần thao tác phê duyệt.
10. Sửa điều chỉnh tạo revision; xóa khôi phục dữ liệu gốc và có audit.
11. Excel có đúng `Chi tiết vào ra`, `Tổng hợp`; tên sheet có dấu.
12. PDF tháng 31 ngày vẫn một trang.
13. Tất cả thời điểm người dùng nhìn thấy theo UTC+7.
14. Kỳ đã chốt từ chối thay đổi cho tới khi được mở lại có lý do.

## 20. Kiểm thử và phát hành

- Unit test cho rounding, lunch overlap, muộn/sớm, phép/WFH, ca nửa ngày và giới hạn.
- Integration test cho import, SQLite, nhiều file, master data, sửa/xóa, Excel và PDF.
- Mỗi bản phát hành phải chạy toàn bộ test tự động.
- Bản Windows phải được build bằng PyInstaller và smoke test khởi động.
- Cần kiểm tra bổ sung trên Windows thật ở scaling 100%, 125% và 150%, cùng Microsoft Excel desktop.

## 21. Rủi ro và hướng mở rộng

- Chính sách ngày lễ âm lịch thay đổi hằng năm: cần cấu hình và xác nhận trước kỳ.
- Chất lượng mã/tên trong file nguồn có thể tạo ánh xạ sai: master data phải được duy trì chính xác.
- Chạy offline trên một máy gây rủi ro mất dữ liệu nếu không backup định kỳ.
- Khi số người dùng tăng, có thể nâng cấp sang cơ sở dữ liệu tập trung, đăng nhập và phân quyền.
- Khi có chính sách ca đêm/ca xoay, cần mở rộng mô hình lịch làm việc thay vì suy diễn từ ca chuẩn hiện tại.
- Khi tích hợp máy chấm công/HRM, phải giữ nguyên lớp dữ liệu nguồn bất biến và audit hiện có.

---

**Kết luận:** TimeDesk là công cụ vận hành chấm công offline, ưu tiên tính chính xác, truy nguyên và khả năng đối soát. Master data là nguồn danh tính chuẩn; dữ liệu chấm công, điều chỉnh và quyền lợi được lưu tách lớp; mọi kết quả báo cáo phải truy ngược được tới nguồn và phiên bản chính sách áp dụng.
