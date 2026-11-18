import { computed, defineComponent, h, ref, watch, type PropType } from 'vue'
import { mpPosterUrl, posterUrl, type PosterSettings } from './presentation.ts'

export default defineComponent({
  props: { value: String, settings: Object as PropType<PosterSettings> },
  setup(props) {
    const direct = computed(() => props.settings && posterUrl(props.value, props.settings.domain))
    const cached = computed(() => direct.value && props.settings && mpPosterUrl(direct.value, props.settings))
    const attempt = ref(0)
    watch(cached, () => { attempt.value = 0 }, { flush: 'sync' })
    return () => {
      if (!cached.value || attempt.value > 1) return null
      const src = attempt.value === 0 ? cached.value : direct.value
      return h('img', { key: src, src, alt: '', loading: 'lazy', decoding: 'async', onError: () => { attempt.value++ } })
    }
  },
})
