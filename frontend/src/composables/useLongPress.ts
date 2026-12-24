import { onBeforeUnmount, ref } from 'vue'

const LONG_PRESS_MS = 1000

/**
 * 长按识别：按下超过 1 秒触发 `onLongPress`，并抑制随后的单击。
 * 返回的 handlers 直接绑定到按钮的 pointer 事件上。
 */
export function useLongPress(onLongPress: () => void, onClick: () => void) {
  const pressing = ref(false)
  let timer: ReturnType<typeof setTimeout> | null = null
  let triggered = false

  function clearTimer(): void {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  function start(): void {
    pressing.value = true
    triggered = false
    clearTimer()
    timer = setTimeout(() => {
      timer = null
      triggered = true
      pressing.value = false
      onLongPress()
    }, LONG_PRESS_MS)
  }

  function stop(): void {
    pressing.value = false
    clearTimer()
  }

  function handleClick(event: MouseEvent): void {
    // 长按已触发时，pointerup 后浏览器仍会派发 click，需要吞掉这一次。
    if (triggered) {
      triggered = false
      event.preventDefault()
      event.stopPropagation()
      return
    }
    onClick()
  }

  onBeforeUnmount(() => {
    clearTimer()
  })

  return {
    pressing,
    // v-on 对象语法要求键名为事件名本身（不带 on 前缀），否则会被再次加前缀。
    handlers: {
      pointerdown: start,
      pointerup: stop,
      pointerleave: stop,
      pointercancel: stop,
      click: handleClick,
    },
  }
}
