---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# Advanced {#advanced}

बाकी sections में वह सब कुछ है जो एक साधारण server या client को चाहिए।
यह section उन रास्तों के लिए है जिनकी ज़रूरत तब पड़ती है जब `MCPServer` की convenience
layer आड़े आने लगे:

* **[Low-level Server](low-level-server.md)**: वह class जिस पर `MCPServer` बना है।
  हाथ से लिखे schemas, `on_*` handlers, आपके लिए कुछ भी check नहीं होता, और आपके अपने custom JSON-RPC
  methods।
* **[Pagination](pagination.md)**: लंबी सूची को low-level `Server` से pages में लौटाएँ।
* **[Middleware](middleware.md)**: हर request और notification के आसपास अपना कोड चलाएँ।
* **[Header parameters](header-parameters.md)**: gateway को tool call उसके किसी एक
  argument के आधार पर route करने दें।

कुछ चीज़ें जिन्हें आप शायद यहाँ ढूँढें, असल में वहीं रखी गई हैं जहाँ उनका इस्तेमाल
होता है:

* **MCP Apps**, **Skills** और **extension लिखना**, ये **[Extensions](extensions.md)** के अंतर्गत हैं।
* **Authorization**, **[चलाना और deploy करना](../run/index.md)** के अंतर्गत है, क्योंकि server
  को वहीं सुरक्षित किया जाता है जहाँ उसे deploy किया जाता है।
* **OAuth**, **identity assertion**, **एक से ज़्यादा servers** से जुड़ना, और
  response **cache**, ये सब **[Clients](../client/index.md)** के अंतर्गत हैं।
* **Multi-round-trip requests** और **Subscriptions**,
  **[आपके handler के अंदर](../handlers/index.md)** के अंतर्गत हैं, क्योंकि दोनों ही ऐसे काम हैं जो
  handler **करता** है।
* **URI templates**, **[Servers](../servers/index.md)** के अंतर्गत है, Resources के बगल में।
* **[Protocol versions](../protocol-versions.md)** और
  **[Deprecated features](../deprecated.md)**, **शुरू करें** के अंतर्गत हैं।

अगर आपको पक्का नहीं पता कि इस section की ज़रूरत है या नहीं, तो नहीं है।
