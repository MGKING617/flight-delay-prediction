<script lang="ts">
  import BrandMark from './components/BrandMark.svelte';
  import LanguageToggle from './components/LanguageToggle.svelte';
  import { applyLocale, readLocale, t, type Locale } from './i18n';
  import PredictionPage from './pages/PredictionPage.svelte';

  let locale = $state<Locale>(readLocale());
  $effect(() => { applyLocale(locale); });
</script>

<div class="app-shell">
  <a class="skip-link" href="#main-content">{t(locale, 'skipToContent')}</a>
  <header class="product-bar">
    <a class="product-brand" href="/" aria-label={t(locale, 'homeLabel')}>
      <BrandMark />
      <strong>창의적문제해결 TermProject</strong>
    </a>
    <div class="product-actions">
      <LanguageToggle {locale} onChange={(next) => { locale = next; }} />
    </div>
  </header>
  <PredictionPage {locale} />
</div>
