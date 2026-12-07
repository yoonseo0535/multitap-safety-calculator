from html import escape
import json
import os
from google import genai
from google.genai import types
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="멀티탭 안전 계산기",
    page_icon="🔌",
    layout="wide",
)

# 가전제품별 평균 소비전력(W) 및 월간 소비전력량(kWh)
APPLIANCES = {
    "냉장고": {"watt": 100, "monthly_kwh": 30},
    "전자레인지": {"watt": 1200, "monthly_kwh": 5},
    "전기밥솥": {"watt": 1000, "monthly_kwh": 20},
    "전기포트": {"watt": 1500, "monthly_kwh": 5},
    "헤어드라이어": {"watt": 1500, "monthly_kwh": 3},
    "선풍기": {"watt": 50, "monthly_kwh": 10},
    "에어컨": {"watt": 1500, "monthly_kwh": 100},
    "TV": {"watt": 100, "monthly_kwh": 15},
    "데스크톱 컴퓨터": {"watt": 300, "monthly_kwh": 30},
    "노트북": {"watt": 65, "monthly_kwh": 10},
    "모니터": {"watt": 30, "monthly_kwh": 5},
    "휴대폰 충전기": {"watt": 15, "monthly_kwh": 2},
    "청소기": {"watt": 1000, "monthly_kwh": 3},
    "세탁기": {"watt": 500, "monthly_kwh": 5},
    "공기청정기": {"watt": 50, "monthly_kwh": 15},
}

try:
  API_KEY = st.secrets["GEMINI_API_KEY"]
except Exception:
  API_KEY = os.getenv("GEMINI_API_KEY")

if "devices" not in st.session_state:
  st.session_state.devices = []

if "next_id" not in st.session_state:
  st.session_state.next_id = 0

if "ai_result" not in st.session_state:
  st.session_state.ai_result = None

if "preview_id" not in st.session_state:
  st.session_state.preview_id = None

if "switches" not in st.session_state:
  st.session_state.switches = {n: False for n in range(1, 9)}

for n, device in enumerate(st.session_state.devices, start=1):
  if "socket" not in device:
    device["socket"] = n
    st.session_state.switches[n] = False

  st.session_state.switches.setdefault(device["socket"], False)
  device.setdefault("minutes_per_day", 0)
  device.setdefault("always_on", True)

  if "monthly_kwh" not in device:
    device["monthly_kwh"] = (
        APPLIANCES.get(device["name"], {}).get("monthly_kwh", 0.0)
    )


def add_device(name, watt, monthly_kwh=0.0):
  socket_count = int(st.session_state.get("selected_size", 4))
  occupied = {device["socket"] for device in st.session_state.devices}
  socket = next(
      (n for n in range(1, socket_count + 1) if n not in occupied), None
  )
  if socket is None:
    return False

  st.session_state.devices.append({
      "id": st.session_state.next_id,
      "name": name,
      "watt": int(watt),
      "socket": socket,
      "minutes_per_day": 0,
      "always_on": True,
      "monthly_kwh": float(monthly_kwh),
  })
  st.session_state.next_id += 1
  return True


def remove_device(device):
  if device is None:
    return
  socket = device["socket"]
  st.session_state.switches[socket] = False
  st.session_state[f"rocker_{socket}"] = False
  if st.session_state.get("preview_id") == device["id"]:
    st.session_state.preview_id = None
  if device in st.session_state.devices:
    st.session_state.devices.remove(device)


def power_plan(devices, switches, target, limit):
  active = [d for d in devices if switches.get(d["socket"], False)]
  projected = sum(d["watt"] for d in active) + target["watt"]
  candidates = [d for d in active if projected - d["watt"] <= limit]
  return projected, candidates


def update_switch(socket, limit):
  state = st.session_state
  key = f"rocker_{socket}"
  device = next((d for d in state.devices if d["socket"] == socket), None)
  if state[key] and device:
    projected, _ = power_plan(state.devices, state.switches, device, limit)
    if projected > limit:
      state[key] = False
      state.preview_id = device["id"]
      return
  state.switches[socket] = state[key]


def apply_plan(target_id, off_id, limit):
  state = st.session_state
  target = next((d for d in state.devices if d["id"] == target_id), None)
  if target is None or state.switches.get(target["socket"], False):
    return False
  projected, candidates = power_plan(state.devices, state.switches, target, limit)
  if projected > limit:
    other = next((d for d in candidates if d["id"] == off_id), None)
    if other is None:
      return False
    state.switches[other["socket"]] = False
    state[f"rocker_{other['socket']}"] = False

  state.switches[target["socket"]] = True
  state[f"rocker_{target['socket']}"] = True
  state.preview_id = None
  return True


def two_digits(value):
  return f"{value:02d}"


def calculate_energy_kwh(watt, minutes_per_day, days):
  """입력한 소비전력으로 매일 지정한 시간만큼 사용할 때의 기간 전력량(kWh)을 계산합니다."""
  return (watt / 1000.0) * (minutes_per_day / 60.0) * days


STRIP_STYLE = """
<style>
.st-key-strip_view {overflow-x:auto;padding:9px 5px 14px 30px;}
[class*="st-key-strip_body_"] {box-sizing:border-box;position:relative;margin:auto;
 padding:20px 10px 17px;border:2px solid #343939;border-radius:36px;background:#fff;
 box-shadow:0 3px 0 #d7dcd9;gap:18px!important;}
[class*="st-key-strip_body_"]::before {content:"";position:absolute;right:100%;top:50%;
 width:26px;height:9px;transform:translateY(-50%);border:2px solid #343939;
 border-right:0;border-radius:3px 0 0 3px;background:white;}
.st-key-strip_view [data-testid="stHorizontalBlock"] {display:flex;flex-wrap:nowrap!important;gap:0!important;}
.st-key-strip_view [data-testid="stColumn"],.st-key-strip_view [data-testid="column"] {
 flex:1 1 0%!important;width:0!important;min-width:0!important;}
.st-key-strip_view [data-testid="stVerticalBlock"] {gap:6px;}
.st-key-strip_view [data-testid="stCheckbox"] label {display:flex;position:relative;cursor:pointer;
 width:65px;max-width:95%;height:30px;margin:0 auto;padding:0;border-radius:20px;}
.st-key-strip_view [data-testid="stCheckbox"] label::after {content:"○ OFF";pointer-events:none;
 position:absolute;inset:0;display:grid;place-items:center;box-sizing:border-box;border-radius:20px;
 border:1px solid #852a31;background:#993940;color:white;font:700 12px/1 system-ui;}
.st-key-strip_view [data-testid="stCheckbox"] label:has(input:checked)::after {content:"Ⅰ ON";background:#d41e30;}
.st-key-strip_view [data-testid="stCheckbox"] label > * {opacity:0;}
.st-key-strip_view [data-testid="stCheckbox"] label:has(input:focus-visible) {outline:3px solid #1979ac;outline-offset:2px;}
.st-key-strip_view [data-testid="stColumn"] [data-testid="stVerticalBlock"] {position:relative;}
.st-key-strip_view [class*="st-key-unplug_"] {
 position:absolute;right:1px;top:35px;width:24px!important;z-index:2;}
.st-key-strip_view [class*="st-key-unplug_"] button {
 position:relative;box-sizing:border-box;width:24px;min-width:24px;max-width:24px;
 height:24px;min-height:24px;max-height:24px;padding:0;border-radius:50%;
 border:1px solid #727879;background:#fff;color:#343939;}
.st-key-strip_view [class*="st-key-unplug_"] button p {
 position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);}
.st-key-strip_view [class*="st-key-unplug_"] button::before,
.st-key-strip_view [class*="st-key-unplug_"] button::after {
 content:"";position:absolute;left:50%;top:50%;width:11px;height:1.6px;
 border-radius:1px;background:currentColor;pointer-events:none;
 transform:translate(-50%,-50%) rotate(45deg);}
.st-key-strip_view [class*="st-key-unplug_"] button::after {
 transform:translate(-50%,-50%) rotate(-45deg);}
.st-key-strip_view [class*="st-key-unplug_"]:has(button:disabled) {visibility:hidden;pointer-events:none;}
.st-key-strip_view [class*="st-key-unplug_"] button:hover {color:#b51f32;border-color:#b51f32;}
.outlet {text-align:center;color:#171717;font-family:system-ui,sans-serif;}
.face {width:90%;max-width:78px;aspect-ratio:1;border:2.5px solid #161616;box-sizing:border-box;
 border-radius:50%;position:relative;background:white;margin:0 auto 3px;}
.face.empty {background:radial-gradient(circle at 34% 36%,#111 0 6%,transparent 7%),
 radial-gradient(circle at 65% 66%,#111 0 6%,transparent 7%),white;}
.face.plug:before {content:"";position:absolute;inset:14%;border-radius:36%;
 background:repeating-linear-gradient(0deg,#3e4343 0 5px,#343838 5px 7px);transform:rotate(35deg);}
.face.plug:after {content:"";position:absolute;width:16%;height:60%;top:40%;left:61%;
 border-radius:8px;background:#363939;transform:rotate(-38deg);}
.outlet small,.outlet strong {display:block;line-height:1.25;}
.outlet small {font-size:11px;color:#535353;}
.outlet strong {font-size:12px;overflow-wrap:anywhere;border:1.5px solid #62716c;
 border-radius:8px;margin:4px 3px 1px;padding:4px 3px;background:#f9fbfa;}
</style>
"""


def horizontal_bars(data, label, value):
  st.vega_lite_chart(
      data,
      {
          "mark": {"type": "bar", "cornerRadiusEnd": 4},
          "encoding": {
              "y": {
                  "field": label,
                  "type": "nominal",
                  "sort": list(data[label]),
                  "axis": {"title": None, "labelAngle": 0},
              },
              "x": {
                  "field": value,
                  "type": "quantitative",
                  "axis": {"title": value, "labelAngle": 0},
              },
              "tooltip": [
                  {"field": label, "type": "nominal"},
                  {"field": value, "type": "quantitative"},
              ],
          },
          "height": {"step": 34},
      },
      use_container_width=True,
  )


def draw_strip(count, rated_power):
  cols = {6: 3, 8: 4}.get(count, count)
  by_socket = {d["socket"]: d for d in st.session_state.devices}
  key = f"strip_body_{count}"

  st.markdown(
      f"""
      <style>
      .st-key-{key} {{
          min-width:{38 + cols * 75}px;
          width:100%;
          max-width:{45 + cols * 110}px;
      }}
      </style>
      """,
      unsafe_allow_html=True,
  )

  with st.container(key="strip_view"):
    with st.container(key=key):
      for start in range(1, count + 1, cols):
        row_sockets = list(range(start, min(start + cols, count + 1)))
        for n, column in zip(row_sockets, st.columns(len(row_sockets))):
          device = by_socket.get(n)
          on = bool(st.session_state.switches.get(n, False))
          widget_key = f"rocker_{n}"
          if widget_key not in st.session_state:
            st.session_state[widget_key] = on

          column.checkbox(
              f"{n}번 구 전원",
              key=widget_key,
              on_change=update_switch,
              args=(n, rated_power),
          )

          name = escape(device["name"]) if device else "비어 있음"
          watts = f' · {int(device["watt"]):,}W' if device else ""
          face = "plug" if device else "empty"

          column.markdown(
              f"""
              <div class="outlet">
                  <div class="face {face}"></div>
                  <small>{n}번 구</small>
                  <strong>{name}{watts}</strong>
              </div>
              """,
              unsafe_allow_html=True,
          )

          column.button(
              f"{n}번 구 기기 삭제",
              key=f"unplug_socket_{n}",
              disabled=device is None,
              on_click=remove_device,
              args=(device,),
          )


@st.fragment
def show_live_strip(count, rated_power):
  draw_strip(count, rated_power)

  preview_id = st.session_state.get("preview_id")
  if preview_id is not None:
    target = next(
        (d for d in st.session_state.devices if d["id"] == preview_id), None
    )
    if target is None or st.session_state.switches.get(target["socket"], False):
      st.session_state.preview_id = None
    else:
      projected, candidates = power_plan(
          st.session_state.devices, st.session_state.switches, target, rated_power
      )
      st.warning(
          f"**{target['socket']}번 구 · {target['name']} ({target['watt']:,}W)**을"
          f" 켜면 예상 소비전력이 **{projected:,}W**가 되어 정격"
          f" ({rated_power:,}W)을 초과합니다."
      )
      if candidates:
        option_map = {
            f"{c['socket']}번 구 · {c['name']} ({c['watt']:,}W 끄기 →"
            f" {projected - c['watt']:,}W)": c["id"]
            for c in candidates
        }
        chosen_label = st.selectbox(
            "대신 끌 기기 선택",
            list(option_map.keys()),
            key=f"plan_choice_{target['id']}",
        )
        c1, c2 = st.columns(2)
        with c1:
          st.button(
              "선택한 기기 끄고 켜기",
              use_container_width=True,
              on_click=apply_plan,
              args=(target["id"], option_map[chosen_label], rated_power),
          )
        with c2:
          if st.button("취소", use_container_width=True):
            st.session_state.preview_id = None
            st.rerun()
      else:
        st.info(
            "켜진 기기 중 한 대만 꺼서는 정격 이내로 맞출 수 없습니다. 여러"
            " 기기를 끄거나 멀티탭 정격을 확인하세요."
        )
        if st.button("알림 닫기", key="close_plan_notice"):
          st.session_state.preview_id = None
          st.rerun()

  total_power = sum(
      int(device["watt"])
      for device in st.session_state.devices
      if st.session_state.switches.get(device["socket"], False)
  )
  remaining_power = rated_power - total_power

  col1, col2 = st.columns(2)
  with col1:
    st.metric("ON 상태의 소비전력", f"{total_power:,} W")
  with col2:
    st.metric("남은 허용 소비전력", f"{remaining_power:,} W")

  if total_power > rated_power:
    st.error("⚠️ 입력한 소비전력이 멀티탭의 정격 허용량을 초과했습니다!")
  else:
    st.success("입력한 소비전력이 멀티탭 정격 허용량 이내입니다.")

  usage = total_power / rated_power if rated_power > 0 else 0.0
  st.progress(min(max(usage, 0.0), 1.0))
  st.write(f"정격 허용량 사용률: {usage * 100:.1f}%")


def analyze_product(photo):
  if not API_KEY:
    st.error(
        "Gemini API 키를 설정해주세요. (.streamlit/secrets.toml 또는 환경변수"
        " GEMINI_API_KEY)"
    )
    return None

  try:
    client = genai.Client(api_key=API_KEY)
    image_part = types.Part.from_bytes(
        data=photo.getvalue(),
        mime_type=photo.type or "image/jpeg",
    )

    prompt = f"""
당신은 가전제품 인식 AI입니다.

사진을 분석하여 다음 정보를 JSON으로 반환하세요.

1. 제품 종류
2. 제품의 정격 소비전력(W)
3. 소비전력 정보의 출처

제품 종류는 다음 목록 중 하나로 작성하세요.
{list(APPLIANCES.keys())}

목록에 없는 제품은 '기타'라고 작성하세요.

소비전력은 제품의 정격 표시에서 실제로 확인된 숫자만 사용하세요.
사진에서 소비전력을 확인할 수 없다면 watt 값은 null로 작성하세요.
제품 종류만 보고 소비전력을 임의로 추측하지 마세요.

반드시 다음 JSON 형식으로 반환하세요.
{{
    "product_name": "전기포트",
    "watt": 1500,
    "source": "정격 표시 인식"
}}
"""

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[prompt, image_part],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
        ),
    )
    return json.loads(response.text)

  except Exception as e:
    st.error(f"AI 분석 중 오류가 발생했습니다: {e}")
    return None


st.title("🔌 멀티탭 안전 계산기")
st.write(
    "AI 카메라로 가전제품을 인식하거나 직접 선택해 멀티탭에 연결된 제품의"
    " 소비전력과 예상 전기요금을 계산합니다."
)
st.divider()

st.markdown(STRIP_STYLE, unsafe_allow_html=True)
info_col, diagram_col = st.columns([1, 1.7], gap="large")
with info_col:
  st.subheader("1. 멀티탭 정보")
  rated_power = st.number_input(
      "멀티탭 정격 허용 소비전력 (W)",
      min_value=100,
      max_value=10000,
      value=2800,
      step=50,
  )
  st.caption(
      "※ 2800W는 초기 예시값입니다. 실제 멀티탭의 정격에 맞게 수정하세요."
  )

  highest_socket = max(
      (d["socket"] for d in st.session_state.devices), default=0
  )

  if "selected_size" not in st.session_state:
    st.session_state.selected_size = max(4, highest_socket)
  if "strip_size_choice" not in st.session_state:
    st.session_state.strip_size_choice = st.session_state.selected_size

  def resize_strip():
    requested = st.session_state.strip_size_choice
    if requested < highest_socket:
      st.session_state.strip_size_choice = st.session_state.selected_size
      st.session_state.size_notice = (
          f"{highest_socket}번 구에 기기가 연결되어 있습니다. 작은 멀티탭으로"
          " 바꾸려면 해당 범위 밖의 기기를 먼저 삭제하세요."
      )
    else:
      st.session_state.selected_size = requested

  sizes = list(range(4, 9))
  if st.session_state.selected_size > 8:
    sizes.append(st.session_state.selected_size)

  socket_count = st.radio(
      "멀티탭 구 수",
      sizes,
      key="strip_size_choice",
      format_func=lambda n: f"{n}구",
      horizontal=True,
      on_change=resize_strip,
  )

  if "size_notice" in st.session_state:
    st.warning(st.session_state.pop("size_notice"))

  st.caption(
      "빨간 스위치를 눌러 켜거나 끄세요. 작은 멀티탭으로 바꾸려면 해당 범위 밖의"
      " 기기를 먼저 삭제하세요."
  )

with diagram_col:
  for device in st.session_state.devices:
    device["watt"] = int(
        st.session_state.get(f"device_{device['id']}", device["watt"])
    )

  show_live_strip(socket_count, rated_power)

  full = len(st.session_state.devices) >= socket_count
  if full:
    st.info(
        "사용 가능한 구가 없습니다. 기기를 삭제하거나 더 큰 멀티탭을"
        " 선택하세요."
    )

st.divider()
camera_col, manual_col = st.columns(2, gap="large")
with camera_col:
  st.subheader("2. AI 가전제품 인식")
  st.write(
      "카메라로 가전제품이나 정격 라벨을 촬영하면 AI가 제품 종류와 정격"
      " 소비전력을 분석합니다."
  )

  photo = st.camera_input("가전제품을 촬영하세요")

  if photo is not None:
    st.image(photo, caption="촬영한 가전제품")
    if st.button("AI 제품 분석", use_container_width=True):
      with st.spinner("AI가 제품을 분석하고 있습니다..."):
        result = analyze_product(photo)
        if result is not None:
          product_name = result.get("product_name")
          watt = result.get("watt")

          if product_name not in APPLIANCES and product_name != "기타":
            product_name = "기타"

          if watt is None and product_name in APPLIANCES:
            watt = APPLIANCES[product_name]["watt"]
            source = "제품별 기본 소비전력 (참고값)"
          elif watt is not None:
            watt = int(watt)
            source = "제품 정격 표시 인식"
          else:
            source = "소비전력 확인 필요"

          st.session_state.ai_result = {
              "name": product_name,
              "watt": watt,
              "source": source,
          }

  if st.session_state.ai_result is not None:
    result = st.session_state.ai_result
    st.divider()
    st.subheader("AI 분석 결과")
    st.success("제품 분석이 완료되었습니다.")
    st.write(f"제품 종류: {result['name']}")

    if result["watt"] is not None:
      st.metric("인식된 소비전력", f"{result['watt']:,} W")
      manual_ai_watt = result["watt"]
    else:
      st.warning("소비전력을 직접 입력해야 합니다.")
      st.caption(f"소비전력 정보: {result['source']}")
      manual_ai_watt = st.number_input(
          "소비전력 직접 입력 (W)",
          min_value=1,
          max_value=10000,
          value=100,
          step=10,
          key="manual_ai_watt",
      )

    if st.button("인식한 제품 추가", use_container_width=True, disabled=full):
      if manual_ai_watt > 0:
        default_kwh = (
            APPLIANCES.get(result["name"], {}).get("monthly_kwh", 0.0)
        )
        add_device(result["name"], manual_ai_watt, default_kwh)
        st.session_state.ai_result = None
        st.rerun()
      else:
        st.warning("소비전력을 확인하고 입력해주세요.")

with manual_col:
  st.subheader("3. 가전제품 직접 추가")
  selected_device = st.selectbox(
      "가전제품 선택",
      list(APPLIANCES.keys()),
  )
  default_watt = APPLIANCES[selected_device]["watt"]
  default_monthly_kwh = APPLIANCES[selected_device]["monthly_kwh"]

  watt = st.number_input(
      "소비전력 (W)",
      min_value=1,
      max_value=10000,
      value=default_watt,
      step=10,
      key=f"new_watt_{selected_device}",
  )

  monthly_kwh = st.number_input(
      "월간 소비전력량 (kWh)",
      min_value=0.0,
      value=float(default_monthly_kwh),
      step=0.1,
      key=f"new_monthly_{selected_device}",
  )

  if st.button("제품 직접 추가", use_container_width=True, disabled=full):
    add_device(selected_device, watt, monthly_kwh)
    st.rerun()

st.divider()
st.subheader("4. 연결된 가전제품 관리")

if not st.session_state.devices:
  st.info("아직 연결된 제품이 없습니다.")
else:
  for device in st.session_state.devices:
    with st.container(border=True, key=f"managed_device_{device['id']}"):
      st.write(
          f"**{device['socket']}번 구 · {device['name']}** "
          f"({device['watt']:,}W)"
      )

      device["always_on"] = st.checkbox(
          "상시 연결",
          value=device.get("always_on", True),
          key=f"always_on_{device['id']}",
      )

      if device["always_on"]:
        device["monthly_kwh"] = st.number_input(
            "월간 소비전력량 (kWh)",
            min_value=0.0,
            value=float(device.get("monthly_kwh", 0.0)),
            step=0.1,
            key=f"monthly_{device['id']}",
        )

        st.caption(
            "평균값이 기본으로 입력되어 있으며, "
            "실제 제품의 소비전력량을 알고 있다면 수정하세요."
        )
      else:
        saved_hours, saved_minutes = divmod(
            device.get("minutes_per_day", 0), 60
        )
        st.caption("하루 평균 사용 시간")
        hour_col, minute_col = st.columns(2)
        hours = hour_col.selectbox(
            "시",
            range(25),
            index=saved_hours,
            format_func=two_digits,
            key=f"hours_{device['id']}",
        )
        minute_key = f"minutes_{device['id']}"
        if hours == 24:
          st.session_state[minute_key] = 0
        minutes = minute_col.selectbox(
            "분",
            range(60),
            index=0 if hours == 24 else saved_minutes,
            format_func=two_digits,
            key=minute_key,
            disabled=hours == 24,
        )
        device["minutes_per_day"] = hours * 60 + minutes

      st.button(
          "제품 삭제",
          key=f"delete_{device['id']}",
          on_click=remove_device,
          args=(device,),
      )

st.divider()
st.subheader("5. 전력 소비량 및 예상 전기요금 분석")
st.write(
    "기기별로 입력한 월간 전력량 또는 하루 사용 시간을 기준으로 "
    "월간 전력 소비량과 예상 전기요금을 분석합니다."
)

unit_price = st.number_input(
    "전력량 단가 (원/kWh)",
    min_value=0.0,
    value=200.0,
    step=10.0,
    help="200원은 시연용 예시입니다. 계산에 사용할 단가로 바꿔 주세요.",
)

st.caption(
    "※ 입력한 단가 하나를 적용한 예상 금액입니다. "
    "누진 구간, 기본요금, 세금 등은 제외합니다."
)

if not st.session_state.devices:
  st.info("제품을 추가하면 분석 결과를 확인할 수 있습니다.")
else:
  total_daily_kwh = 0.0
  total_monthly_kwh = 0.0
  rows = []

  for device in st.session_state.devices:
    if device.get("always_on", True):
      monthly_kwh = float(device.get("monthly_kwh", 0.0))
      usage_time = "월간 평균값 기준"
    else:
      minutes = int(device.get("minutes_per_day", 0))
      monthly_kwh = calculate_energy_kwh(device["watt"], minutes, 30)
      usage_time = f"하루 {minutes // 60:02d}시간 {minutes % 60:02d}분"

    daily_kwh = monthly_kwh / 30.0
    total_daily_kwh += daily_kwh
    total_monthly_kwh += monthly_kwh

    rows.append({
        "기기": f"{device['socket']}번 구 · {device['name']}",
        "소비전력 (W)": f"{int(device['watt']):,}",
        "사용 방식": usage_time,
        "월간 소비전력량 (kWh)": round(monthly_kwh, 3),
        "월간 예상 요금 (원)": round(monthly_kwh * unit_price),
    })

  monthly_cost = total_monthly_kwh * unit_price

  st.divider()
  st.markdown("### ① 월간 전력 소비량")

  col1, col2 = st.columns(2)
  col1.metric("월간 예상 소비전력량", f"{total_monthly_kwh:,.2f} kWh")
  col2.metric("월간 예상 전기요금", f"{monthly_cost:,.0f} 원")

  st.markdown("#### 가전제품별 소비전력량")
  sorted_rows = sorted(
      rows, key=lambda x: x["월간 소비전력량 (kWh)"], reverse=True
  )
  chart_data = pd.DataFrame({
      "기기": [r["기기"] for r in sorted_rows],
      "월간 소비전력량 (kWh)": [
          r["월간 소비전력량 (kWh)"] for r in sorted_rows
      ],
  })
  horizontal_bars(chart_data, "기기", "월간 소비전력량 (kWh)")

  st.write("**전력 소비량 TOP 3**")
  for i, row in enumerate(sorted_rows[:3], start=1):
    st.write(
        f"{i}위. {row['기기']} : "
        f"{row['월간 소비전력량 (kWh)']:,.2f} kWh"
    )

  st.markdown("#### 가전제품별 월간 사용량 및 요금")
  st.dataframe(
      rows,
      use_container_width=True,
      hide_index=True,
      column_config={
          "기기": st.column_config.TextColumn(width="medium"),
          "소비전력 (W)": st.column_config.TextColumn(width="small"),
          "사용 방식": st.column_config.TextColumn(width="medium"),
          "월간 소비전력량 (kWh)": st.column_config.NumberColumn(width="small"),
          "월간 예상 요금 (원)": st.column_config.NumberColumn(width="small"),
      },
  )

  st.divider()
  st.markdown("### ② 월별 예상 전기요금 비교")
  st.write(
      "현재 입력한 사용량이 유지된다고 가정했을 때 "
      "기간별 예상 전기요금을 비교합니다."
  )

  month_data = pd.DataFrame({
      "사용 기간": [f"{i}개월" for i in range(1, 7)],
      "예상 전기요금 (원)": [monthly_cost * i for i in range(1, 7)],
  })
  horizontal_bars(month_data, "사용 기간", "예상 전기요금 (원)")

  for i, cost in enumerate(month_data["예상 전기요금 (원)"], start=1):
    st.write(f"**{i}개월:** {cost:,.0f}원")

  st.caption(
      "※ 한 달은 30일로 계산하며, 현재 입력한 사용량이 "
      "매일 동일하게 유지된다는 가정에 따른 예상값입니다."
  )
