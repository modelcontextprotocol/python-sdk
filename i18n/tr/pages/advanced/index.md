---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# İleri düzey {#advanced}

Diğer bölümler, sıradan bir sunucunun ya da istemcinin ihtiyaç duyduğu her şeyi kapsar.
Bu bölüm ise `MCPServer`'ın kolaylık katmanı size engel olduğunda başvuracağınız
kaçış yollarını içerir:

* **[Alt düzey Server](low-level-server.md)**: `MCPServer`'ın üzerine kurulduğu sınıf.
  Elle yazılmış şemalar, `on_*` işleyicileri, sizin yerinize denetlenen hiçbir şey yok
  ve kendinize ait özel JSON-RPC metotları.
* **[Sayfalama](pagination.md)**: alt düzey `Server`'dan uzun bir listeyi sayfalar hâlinde döndürün.
* **[Middleware](middleware.md)**: her isteğin ve bildirimin çevresinde kendi kodunuzu çalıştırın.
* **[Başlık parametreleri](header-parameters.md)**: bir ağ geçidinin, araç çağrısını
  argümanlarından birine göre yönlendirmesini sağlayın.

Burada aramanız gayet doğal olan birkaç konu ise aslında onları kullanacağınız yerde
duruyor:

* **MCP Apps**, **Skills** ve **uzantı yazma** konuları **[Uzantılar](extensions.md)** altında.
* **Yetkilendirme**, **[Çalıştırma ve dağıtım](../run/index.md)** altında; çünkü
  bir sunucuyu dağıttığınız yerde korursunuz.
* **OAuth**, **kimlik beyanı**, **birden çok sunucuya** bağlanma ve yanıt
  **önbelleği**, hepsi **[İstemciler](../client/index.md)** altında.
* **Çok turlu istekler** (multi-round-trip) ve **Abonelikler**,
  **[İşleyicinin içinde](../handlers/index.md)** altında; çünkü ikisi de bir
  işleyicinin *yaptığı* şeyler.
* **URI şablonları**, **[Sunucular](../servers/index.md)** altında, Kaynaklar'ın hemen yanında.
* **[Protokol sürümleri](../protocol-versions.md)** ve
  **[Kullanım dışı özellikler](../deprecated.md)**, **Başlarken** altında.

Bu bölüme ihtiyacınız olup olmadığından emin değilseniz, yok demektir.
