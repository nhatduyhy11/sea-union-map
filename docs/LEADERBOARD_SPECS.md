# Leaderboard & Canvas Filter Specs (Bảng Xếp Hạng & Lọc Canvas)

> Tài liệu đặc tả mô hình bảng xếp hạng (BXH), cơ chế lọc bản đồ (filter canvas) và quy tắc tương tác UI/UX trên web frontend.
> Hợp đồng hành vi đã thống nhất với chủ dự án, kế thừa và làm rõ cấu trúc event từ [docs/sea/SEA_STRUCTURE.md](sea/SEA_STRUCTURE.md) §3.2.

---

## 1. Bối cảnh: In-game vs Web Frontend

### 1.1. Bảng xếp hạng trong game (nguồn gốc)

Theo ghi nhận từ capture thực tế ([docs/sea/SEA_STRUCTURE.md](sea/SEA_STRUCTURE.md) §3.2, §3.3, §3.7):

- **Giao diện game chỉ có 2 tab:** "XH Phe" (xếp hạng 4 phe) và "XH điểm" (BXH cá nhân top-K).
- **Node leaderboard:** Mỗi cứ điểm có một popup BXH riêng (top-N người chơi gây Điểm ST tại cứ điểm đó).
- **Tổng quan phe:** mỗi phe một trang, mỗi guild một dòng kèm tổng Điểm ST của guild (§3.4).

### 1.2. Web Frontend tổng hợp & thứ tự tab

Web frontend tái cấu trúc dữ liệu thành **3 tab** theo thứ tự:
$$\text{Phe} \longrightarrow \text{Cá nhân} \longrightarrow \text{Cứ điểm}$$

- **Tab Phe:** Đưa lên đầu vì là góc nhìn chiến thuật tổng quan quan trọng nhất; hiển thị 4 phe theo thứ tự cố định, drill-down từ Phe → Guild → Thành viên.
- **Tab Cá nhân:** Theo dõi phân bố đóng góp của các top player toàn bản đồ.
- **Tab Cứ điểm:** Danh sách các đảo (không gồm căn cứ), mặc định theo số đảo (`1-1 → 1-2 → … → 2-x → trung tâm`); lọc theo phe đang chiếm và sort theo tổng Điểm ST (§2.3).

Vào app BXH hiển thị sẵn bảng Phe. BXH và inspector đảo là hai vùng độc lập: mở chi tiết đảo không thay bảng BXH hoặc reset filter/accordion.

### 1.3. Nguồn dữ liệu & Giới hạn đối chiếu

Contract: **mỗi tab dùng đúng bảng server của tab đó**, chỉ những chỗ server không có dữ liệu mới derive từ node boards (board 118). Tự cộng điểm từ node boards làm lệch thứ tự so với game nên không dùng cho số liệu chính.

- **Tab Cá nhân:** rows = **board 117 của server** (BXH điểm, top-200: rank, player id, điểm, phe từ `additionInfo`; dump `playerBoard`). Không tự cộng điểm. Phần **expand** ("player này contribute vào đâu") mới match node boards 118 theo player id — node board là top-N/node nên đảo có thể thiếu nếu player không lọt top-N.
- **Tab Phe:** guild rows + điểm guild = bảng **"Tổng quan phe"** của server (dump `factionGuilds`, key theo `guildId`); board 116 chỉ trả 4 row phe nên không đủ cho guild. Điểm phe = tổng điểm các guild row. Lực chiến guild lấy từ guild brief, thiếu thì cộng LC của member. **Duy nhất** danh sách thành viên trong guild expand được derive từ node boards (match guild qua `guildId` trong brief của member); player không có `guildId` hoặc `guildId` không có row server rơi vào bucket **"Không guild"**. Nhiên liệu + highlight: nhiên liệu = bảng **BXH Phe của game** (dump `fuel`, `0x72/0x001c`), hiển thị ngay dưới tổng điểm phe ở cột phải row (dump thiếu `fuel` thì ẩn); phe nhiên liệu cao nhất được highlight viền trái (`rankFactionsForHighlight`), dump thiếu `fuel` thì highlight fallback theo Điểm phe. Dòng thống kê hiển thị `Đảo chiếm`, `Đủ điểm`, `Đánh` và loại căn cứ phe; điểm tại đảo lấy từ `nodeFactionScores`, thiếu thì cộng node board như `scoresForNode` (§2.3). Số hạng đầu row vẫn là thứ hạng theo Điểm phe.
- **Tab Cứ điểm:** điểm từng phe tại node, tổng, % phe dẫn và ngưỡng chiếm = **node state `0x72/0x0012` của server** (dump `nodeFactionScores`); NodeDetails và popup trên canvas dùng cùng số này. Danh sách player trong inspector là **board 118 per-node** nên ở node bị cắt Σ điểm player < điểm phe. Dump không có `nodeFactionScores` thì FE cộng board 118 (thấp hơn thật ở node đông).
- **Giới hạn đã biết:** server cắt top-20/node (verify:
  [SOCKET_PROTOCOL.md](sea/SOCKET_PROTOCOL.md) §3.5), top-200 global; player/guild
  ngoài ngưỡng không có dữ liệu, chấp nhận lệch (intent §5). 16 player S513/S514
  server không trả brief. Guild không member nào có brief hiển thị tên `#<guildId>`.

### 1.4. Tên phe & màu

- **Không dùng hướng** (Đông/Tây/Nam/Bắc) ở bất kỳ text UI nào. Tên phe = **tên đầy đủ của base in-game**. `id` nội bộ (`east`/`south`/`north`/`west`) giữ nguyên, chỉ là khoá dữ liệu.
- **Thứ tự hiển thị cố định** (danh sách Tab Phe, pill lọc Tab Cứ điểm, legend chân canvas): **Vịnh Thao Thiết → Long Khư U Ám → Thần Tự Lấp Lánh → Thánh Đảo Lạnh Giá**. List phe không sort lại theo điểm; số hạng ở đầu row vẫn là thứ hạng theo Điểm phe.
- **Hai field màu** mỗi phe ([`src/data/factions.ts`](../src/data/factions.ts)), tách riêng để có thể đổi độc lập; Owner chốt (2026-10-29) hiện dùng **chung một giá trị** cho cả hai:
  - `color` — edge, swatch, viền đảo, icon căn cứ, bar điểm, tint row.
  - `labelColor` — **mọi text label tên phe**: pill, row BXH, legend chân canvas (swatch dùng `color`, text dùng `labelColor`), tooltip node, tag chủ đảo, dòng phe của player.

| Phe (base)         | `id`    | `color` = `labelColor` | Icon (`lucide-react`) |
| ------------------ | ------- | ---------------------- | --------------------- |
| Vịnh Thao Thiết    | `east`  | xanh lam `#1e9cf0`     | `ZodiacAries`         |
| Long Khư U Ám      | `south` | cam `#e8590c`          | `Flame`               |
| Thần Tự Lấp Lánh   | `north` | vàng `#e6ad00`         | `Sparkles`            |
| Thánh Đảo Lạnh Giá | `west`  | tím `#8e44d8`          | `Snowflake`           |

`color` dùng chung cho swatch/viền đảo/bar điểm, trừ edge connection trên canvas đọc `edgeColor` trước (`faction.edgeColor ?? faction.color`): phe vàng đậm hơn một bậc (`#cc9a00`) vì màu chuẩn bị chìm ở opacity 0.7 trên nền giấy canvas; các phe còn lại dùng `color`.

- **Icon đại diện phe ([`src/components/shared/faction/factionIcons.ts`](../src/components/shared/faction/factionIcons.ts)):**
  - **Base nodes trên canvas:** 4 căn cứ phe hiển thị icon tương ứng của phe (`ZodiacAries`, `Flame`, `Sparkles`, `Snowflake`), Các node còn lại phân loại icon theo [CANVAS_ICONS.md](CANVAS_ICONS.md); `Anchor` / `Castle` dành cho node trung lập chưa có điểm hoặc fallback, node có chủ có thể không có icon trạng thái. Badge header tại panel chi tiết ([`NodeDetails`](../src/components/panels/NodeDetails/index.tsx)) cũng hiển thị icon phe này khi chọn căn cứ.
  - **Avatar người chơi ([`PlayerIdentity`](../src/components/shared/PlayerIdentity.tsx)):** BXH cá nhân (và bảng người chơi) dùng icon phe với màu `labelColor` trên nền nhạt làm avatar thay vì chữ cái đầu tên player.
  - **BXH Phe ([`FactionBoard`](../src/components/panels/leaderboard/faction/FactionBoard.tsx)):** Cờ/avatar đại diện phe dùng icon phe với màu `labelColor` trên nền nhạt thay vì chữ cái đầu tên phe.
  - **Legend chân canvas ([`FactionLegend`](../src/components/map/map-footer/FactionLegend.tsx)):** Hiển thị icon tương ứng của phe thay vì ô vuông màu.

### 1.5. Tên đảo hiển thị

- `_name` của camp in-game dính sẵn display-id (`"1-15Đảo Xích Đu"`, `"Khu nghỉ dưỡng Trường Đảo 3-2"`). Frontend **bỏ token id khỏi tên** (`displayNameOf` trong [`src/data/sea-live/join.ts`](../src/data/sea-live/join.ts)) và tự ghép id riêng khi cần → `1-15 Đảo Xích Đu`, không lặp `1-15 1-15Đảo…`.

---

## 2. Mô hình tương tác (Interaction Contract)

### 2.1. Filter guild/player và highlight danh sách đảo

- Filter đóng góp guild/player chỉ có **một giá trị tại một thời điểm**:
  $$\text{Filter} \in \{\text{null (all)}, \text{guild(guildId)}, \text{player(id)}\}$$
- Guild filter dùng `guildId` của game làm identity (hai guild cùng tên vẫn tách biệt); bucket "Không guild" dùng chính chuỗi `"Không guild"`.
- Mở row phe chỉ điều khiển accordion, không đặt filter guild/player. Tab Cứ điểm có bộ lọc danh sách theo phe sở hữu/trạng thái/boss/ngày; kết quả được lưu riêng ở `rankingHighlight`. Inspector căn cứ dùng `baseHighlight`, được ưu tiên khi cả hai tập highlight cùng tồn tại.
- **Hiển thị khi filter bật:** node có đóng góp của guild/player được highlight, node còn lại bị dim; guild/player không có trong index → mọi node dim. Edge không highlight theo filter — toàn bộ edge chỉ bị dim (edge phe opacity 0.2, edge trung lập 0.12) để node được highlight nổi lên. Không filter → edge ở trạng thái nghỉ (edge phe 0.7, trung lập theo opacity cấu hình).
- **Legend chân canvas:** **display-only** (swatch `color` + tên phe `labelColor`), không có tương tác lọc.

### Bố cục responsive

- Card phe trong BXH và chi tiết căn cứ đổi theo chiều rộng card: khi vùng tóm tắt rộng ≤260px, ba thống kê đảo xuống hàng riêng; tên có thể xuống dòng, điểm và nhiên liệu giữ đủ nội dung.

- Canvas lấy phần chiều cao còn lại sau các vùng điều khiển trong workspace; không dùng tỉ lệ vuông cố định. Ở ≤1200px, header ứng dụng và cụm map/điều khiển chiếm một viewport trước BXH; chiều cao tối thiểu của map được ưu tiên khi màn quá nhỏ hoặc nội dung điều khiển xuống nhiều dòng.
- Màn ngang rộng ≤1000px và cao ≤760px, hoặc màn ngang cao ≤600px, dùng header/heading/toolbar/footer gọn. Mobile dọc cao ≤650px giảm khoảng cách và giữ canvas tối thiểu 160px; các chế độ khác giữ tối thiểu `min(180px, 36dvh)`. Legend và lịch sử luôn có đủ chiều cao nội dung, không đè lên BXH.
- Zoom ban đầu và trần zoom dùng breakpoint 1000px, cập nhật khi đổi kích thước; khoảng 1001–1200px giữ fit toàn map dù BXH đã xếp dưới. Nút Toàn cảnh vẫn fit toàn map; đảo đang mở được căn theo vùng canvas còn nhìn thấy.

### 2.2. Filter Mode (Header chung của BXH)

- Trên đỉnh panel BXH có header chung gồm eyebrow `"TOÀN CHIẾN TRƯỜNG"` và checkbox **`"Chọn nhiều"`** (mặc định: tắt). Giá trị checkbox là nghịch đảo của `filterMode`: bỏ chọn = lọc canvas, chọn = xem tự do.
- **Khi bật Filter mode (mặc định):**
  - Accordion đồng bộ với Filter: Mở một guild/player đồng nghĩa với việc lọc canvas theo mục đó.
  - Mỗi cấp chỉ một mục mở tại một thời điểm (một phe, một guild, một player).
- **Khi tắt Filter mode (Xem tự do):**
  - Bật "Chọn nhiều" gọi `setFilterMode(false)` và `resetRankingView()` — gỡ filter guild/player, đóng accordion do store quản lý.
  - Tab Phe / Cá nhân dùng `<details>` đa mở tự do; member trong guild chỉ hiển thị, không bấm được.
  - Mở guild/player không lọc canvas; dòng đảo trong BXH cá nhân vẫn hỗ trợ preview và mở inspector.
- **Tab Cứ điểm:** lọc danh sách hoạt động ở cả hai mode; chỉ highlight kết quả trên canvas khi `filterMode` bật (§2.3).
- **Trạng thái lưu trữ:** `filterMode` là state của panel ([`src/stores/panel.ts`](../src/stores/panel.ts)), **không bị reset** khi chuyển tab BXH, đổi cụm hay đổi ngày.
- **Đổi cụm / ngày:** đổi cụm server (server switcher, `selectServer`) gọi `resetRankingView()` — filter canvas về all + đóng hết accordion (guild/player cụm cũ không còn nghĩa). Đổi ngày (thanh Lịch sử, `selectDay`) **không reset**: guildId/playerId ổn định trong cùng cụm nên filter vẫn áp lên data ngày mới.

### 2.3. Quy tắc chi tiết từng Tab

#### Tab Phe (Drill-down: Phe → Guild → Thành viên)

- **Danh sách phe:** hiển thị 4 phe theo thứ tự cố định (§1.4), mở row để xem guild; không có sub-tab phe.
- **Checkbox "Sắp xếp theo điểm"** (mặc định tắt, state local của board): tắt → cả guild và member sort theo lực chiến giảm dần (hoà thì theo điểm); bật → cả guild và member sort theo Điểm ST giảm dần. Bucket "Không guild" sort chung với các guild khác.
- **Row phe:** số hạng theo Điểm phe; phe dẫn đầu nhiên liệu có viền trái màu phe (`rankFactionsForHighlight`, thiếu `fuel` thì fallback theo Điểm phe). Hiển thị tên phe, số guild/tổng LC và ba số đếm không gồm căn cứ: **Đảo chiếm** = đang sở hữu, **Đủ điểm** = có điểm đạt ngưỡng claim, **Đánh** = mọi đảo phe có điểm, gồm cả đảo đang chiếm. Cột phải là tổng điểm phe và nhiên liệu (thiếu `fuel` thì ẩn). Tiêu đề board kèm tổng điểm ST của 4 phe.
- **Mở/đóng row phe (filter mode):** accordion một phe tại một thời điểm, thuần view — không filter canvas. Ngoại lệ: nếu thao tác làm guild đang mở biến mất khỏi view (đóng phe chứa guild đó, hoặc mở phe khác) → reset view toàn phần (filter về all) rồi mới mở phe mới.
- **Row guild:** 2 dòng `Tên guild [LC]` / `P người · N đảo` (luôn hiển thị; `[—]` khi guild brief rỗng và không member nào có power). Điểm guild là điểm server.
- **Click Guild row (filter mode):** mở danh sách thành viên (sort theo checkbox "Sắp xếp theo điểm"), đồng thời filter canvas theo guild:
  - Highlight toàn bộ các node mà thành viên trong guild có đóng góp.
  - Row guild đang mở được tint nhẹ màu phe.
  - Chỉ một guild được mở tại một thời điểm. Đóng guild → filter canvas về `all`, phe chứa guild vẫn giữ mở.
- **Click Member row (trong guild đang mở):**
  - Lần 1: Chuyển filter canvas sang cá nhân người chơi đó (highlight chỉ những node người này đánh). Member được chọn tint đậm hơn trong list.
  - Lần 2 (click lại chính người đó): Quay lại filter theo guild cha. Guild vẫn giữ trạng thái mở.

#### Tab Cá nhân (Accordion theo Player)

- Thứ tự + điểm theo board 117 của server; số hạng đầu row luôn là hạng server (board 117), không đổi theo sort. Avatar hiển thị icon đại diện phe thay vì chữ cái đầu tên; hai dòng `Tên | LC` / `Bang · N đảo` — dòng tên chữ đen, dòng dưới tint `labelColor` như cũ; không lặp tên phe (màu thể hiện phe); LC lấy từ brief (`dump briefs.power`), player không brief thì chỉ tên. Checkbox **"Sắp xếp theo lực chiến"** (mặc định tắt, state local — tự reset khi rời board): bật = LC giảm dần (player không LC chạm đáy, giữ thứ tự server), tắt = thứ tự server.
- Filter mode: accordion, mỗi thời điểm chỉ mở tối đa 1 player. Mở một player = filter canvas theo player đó (dùng chung logic filter với khi click member ở Tab Phe). Đóng player đang mở → reset view toàn phần.
- Dòng đảo trong phần expand hiển thị `Đảo <id>`, điểm tăng so với ngày trước và tổng đóng góp. Hover/focus highlight và preview popup, giữ nguyên camera. Click mở inspector và giữ nguyên BXH/filter. Player không có dữ liệu đóng góp tại node nào thì expand rỗng.

#### Tab Cứ điểm (Danh sách và mở inspector)

- State lọc và sort là local của board, rời board là reset. Lọc list chạy ở cả hai mode; khi `filterMode` bật, tập kết quả được highlight trên canvas qua `rankingHighlight`. Bỏ lọc, tắt `filterMode` hoặc rời board sẽ gỡ highlight này, không đổi filter guild/player.
- **Tiêu đề** đếm số cứ điểm đang hiển thị: `Xếp hạng cứ điểm (N)`.
- **Pill lọc theo phe chiếm:** `Tất cả` + 4 phe (thứ tự cố định, text theo `labelColor`) + `Chưa chiếm` (đảo trung lập — owner server rỗng). Bấm lại pill đang chọn → về `Tất cả`.
- **Lọc bổ sung:** pill trạng thái dùng cùng phân loại icon với canvas; lọc boss và nút **Nay** (điểm tăng trong ngày > 0) kết hợp AND với pill phe/trạng thái.
- **Thứ tự mặc định:** theo số đảo (`1-1, 1-2, …, 1-n, 2-1, …`, trung tâm cuối) — so từng đoạn số, không so chuỗi. Nút **"Sắp xếp theo điểm"** xoay vòng theo tổng Điểm ST: không sort → giảm dần → tăng dần → không sort.
- **Row đảo:** `<id> <tên đảo>` / `K phe · <điểm phe cao nhất> (x%)` (màu `labelColor` của phe đó, % so với tổng điểm đảo, làm tròn xuống). Đảo trung lập thì nối thêm `/ <claimThreshold>`; đảo chưa có điểm chỉ hiển thị `/ <claimThreshold>`. Đảo có owner được tint màu phe chủ (nền nhạt + viền trái).
- **Hover dòng đảo:** hiện popup trên canvas; rời dòng thì gỡ hover.
- **Click dòng đảo:** chọn đảo, mở inspector và xoá query tìm kiếm. Canvas tự căn đảo theo vùng còn nhìn thấy; BXH, filter và accordion giữ nguyên. Row không có phần expand.
- **Inspector đảo:** tiêu đề và nút đóng luôn hiện; chỉ vùng thanh điểm/người chơi cuộn. Nền boss đứng yên trong vùng cuộn, bắt đầu ngang mép trên thanh điểm đầu tiên; không phủ tiêu đề. Trên 1200px đặt inspector cạnh canvas và BXH ở cột phải. Từ 1200px trở xuống BXH xếp dưới map và cuộn theo trang; inspector vẫn cạnh canvas ở 1001–1200px. Từ 1000px trở xuống inspector dùng bottom sheet, riêng màn ngang cao ≤760px dùng panel trượt từ phải rộng 280–360px, cao bằng viewport và không có tay kéo. Panel phải không đổi mức mở rộng đã chọn của bottom sheet khi xoay màn. Tay kéo: vuốt lên mở rộng; vuốt xuống khi mở rộng thì thu gọn, khi thu gọn thì đóng; bấm tay kéo đổi giữa hai mức cao. Cuộn danh sách không điều khiển sheet. Mức mở rộng giữ nguyên khi đổi đảo trong cùng lần mở, đóng rồi mở lại bắt đầu thu gọn. Nút × có vùng bấm 44×44px trên sheet.
- **Căn đảo khi dùng panel phải:** camera căn vào phần map còn thấy bên trái panel. Nếu chiều cao map nhìn thấy nhỏ hơn `min(240px, chiều cao map)`, cuộn trang để đưa map vào màn trước khi căn đảo; bottom sheet giữ nguyên vị trí cuộn trang.
- **Chuyển động inspector:** sheet trượt dọc, panel phải trượt ngang; mở/đóng và chuyển chiều cao sheet trong 220ms; giữ nội dung đến hết animation đóng. Với `prefers-reduced-motion: reduce`, bỏ animation/transition của sheet và animation căn camera.
- **Zoom chi tiết đảo:** Mức tự động 38%; giữ zoom hiện tại nếu gần hơn, giảm khi cần để đảo vừa vùng map không bị panel che. Chỉ pan đủ để đảo và nhãn cách mép vùng nhìn thấy.
- **Đóng inspector:** nút × hoặc Esc bỏ chọn đảo và khôi phục góc nhìn trước khi mở chi tiết; đổi đảo trong inspector không ghi đè góc gốc. Giữ nguyên filter BXH; lệnh chuyển sang xem phe ưu tiên camera của phe. Esc trong ô tìm kiếm có chữ chỉ xoá query.

### 2.4. Quy tắc Reset View

`resetRankingView()` đưa filter canvas về `all` và đóng toàn bộ expansion (phe, guild, member, player). Được gọi khi:

1. Chuyển đổi giữa các tab BXH (Phe ↔ Cá nhân ↔ Cứ điểm).
2. Nút Reset trên toolbar (`resetAll`): đồng thời đóng inspector và xoá query tìm kiếm.
3. Tắt Filter mode.
4. Đổi cụm server.
5. Đóng player đang mở (Tab Cá nhân), hoặc thao tác phe làm guild đang mở biến mất khỏi view (§2.3).

Đóng guild đang mở **không** reset toàn phần: chỉ gỡ filter + thu guild, phe vẫn mở.

Mở/đóng inspector từ canvas, BXH hoặc tìm kiếm không gọi `resetRankingView()`. Hàm reset giữ nguyên `filterMode`; chỉ thao tác checkbox "Chọn nhiều" đổi mode.

### 2.5. Chip Overlay góc canvas

- Khi có filter guild hoặc player đang hoạt động, góc trên canvas hiển thị chip trạng thái: icon kiếm (guild) hoặc icon người (player) + tên + nút `✕`.
- Tên guild tra từ `guildNames` theo `guildId`; tên player tra từ danh sách player; không tìm thấy thì hiển thị id.
- Bấm `✕` trên chip hủy filter, đưa canvas về `all`. Accordion BXH không bị đóng theo.

---

## 3. Kiến trúc Code & Ánh xạ triển khai

| Tầng / File                                                                                             | Trách nhiệm triển khai                                                                                                                                                                                                                                                            |
| :------------------------------------------------------------------------------------------------------ | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`src/stores/mapView.ts`](../src/stores/mapView.ts)                                                     | State `filter: MapFilter \| null` + `setFilter`, `toggleFilter`, `resetFilter`; kèm `showAll` (toggle "Điểm toàn map"), `rankingHighlight` và `baseHighlight` (ưu tiên căn cứ).                                                                                                   |
| [`src/stores/panel.ts`](../src/stores/panel.ts)                                                         | `board`, `query`, `filterMode: boolean`, state expansion (`openFaction`, `openGuild`, `selectedMember`, `openPlayer`).                                                                                                                                                            |
| [`src/stores/commands.ts`](../src/stores/commands.ts)                                                   | Gom các tương tác đa store: `openIsland`, `closeIsland`, `resetAll`, `setRankingBoard`, `setFilterMode`, `resetRankingView`, `toggleFactionView`, `toggleGuildFilter`, `selectGuildMember`, `togglePlayerFilter`, `resetCanvasFilter`.                                            |
| [`src/stores/dataset.ts`](../src/stores/dataset.ts)                                                     | Giữ bộ data đang xem (cụm × ngày); `selectServer` reset view BXH, `selectDay` giữ nguyên filter.                                                                                                                                                                                  |
| [`src/domain/selectors/board/`](../src/domain/selectors/board/)                                         | `buildFactionBoard` + `rankFactions` (Tab Phe), `rankFactionsForHighlight` (highlight phe dẫn đầu nhiên liệu, fallback Điểm phe), `buildGuild` + `sortGuilds` + `NO_GUILD` (guild/member), `buildServerLeaderboard` (Tab Cá nhân), `buildNodeBoard` (Tab Cứ điểm, thứ tự số đảo). |
| [`src/domain/mapData.ts`](../src/domain/mapData.ts)                                                     | `buildMapData(dump)` dựng các board + index `nodeIdsByGuild` / `nodeIdsByPlayer` và `guildNames`, `players` cho chip; component đọc qua `useMapData()`.                                                                                                                           |
| [`src/domain/buildMapNodes.ts`](../src/domain/buildMapNodes.ts)                                         | `MapFilter` (`kind: "guild" \| "player"`, `id: string`); `matchNodeIds` (filter → tập node highlight) và `buildMapNodes` dựng node dim/highlight. Edge được dựng riêng ở [`buildMapEdges.ts`](../src/domain/buildMapEdges.ts).                                                    |
| [`src/hooks/useFocusIsland.ts`](../src/hooks/useFocusIsland.ts)                                         | `useFocusIsland` mở inspector và xoá query; `usePreviewIsland` highlight và preview popup, giữ nguyên camera.                                                                                                                                                                     |
| [`src/components/map/FilterChip.tsx`](../src/components/map/FilterChip.tsx)                             | Chip overlay hiển thị filter hiện tại và nút đóng `✕`.                                                                                                                                                                                                                            |
| [`src/components/map/map-footer/FactionLegend.tsx`](../src/components/map/map-footer/FactionLegend.tsx) | Legend display-only.                                                                                                                                                                                                                                                              |
| [`src/components/shared/faction/factionIcons.ts`](../src/components/shared/faction/factionIcons.ts)     | Mapping icon Lucide cho 4 phe (`ZodiacAries`, `Flame`, `Sparkles`, `Snowflake`) và helper `getFactionIcon`.                                                                                                                                                                       |
| [`src/components/shared/PlayerIdentity.tsx`](../src/components/shared/PlayerIdentity.tsx)               | Hiển thị định danh player kèm avatar icon phe, tên, lực chiến (`[HandFist]`), bang hội và số đảo.                                                                                                                                                                                 |
| [`src/components/panels/leaderboard/`](../src/components/panels/leaderboard/)                           | `Leaderboard` (header + tab), `FactionBoard`, `GuildAccordion` (`GuildList`, member list), `PlayerBoard`, `NodeBoard`.                                                                                                                                                            |
