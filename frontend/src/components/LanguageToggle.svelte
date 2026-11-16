<script lang="ts">
  import { t, type Locale } from '../i18n';

  interface Props {
    locale?: Locale;
    onChange?: (locale: Locale) => void;
  }

  let { locale = 'ko', onChange = () => {} }: Props = $props();

  function toggle() {
    onChange(locale === 'ko' ? 'en' : 'ko');
  }
</script>

<button
  class="language-toggle"
  type="button"
  aria-label={locale === 'ko' ? t(locale, 'switchToEnglish') : t(locale, 'switchToKorean')}
  onclick={toggle}
>
  <span class:active={locale === 'ko'}>KO</span>
  <i aria-hidden="true">/</i>
  <span class:active={locale === 'en'}>EN</span>
</button>
