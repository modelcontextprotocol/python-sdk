---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# 進階 {#advanced}

其他章節已經涵蓋了一般伺服器或用戶端需要的一切。這一節是當 `MCPServer` 的便利層反而礙事時，可以拿來用的逃生門：

* **[低階 Server](low-level-server.md)**：`MCPServer` 建構於其上的類別。手寫的 schema、`on_*` 處理函式、沒有任何東西會幫你檢查，還可以加上自訂的 JSON-RPC 方法。
* **[分頁](pagination.md)**：從低階 `Server` 以分頁的方式回傳很長的清單。
* **[中介軟體](middleware.md)**：在每個請求和通知的前後執行自己的程式碼。
* **[標頭參數](header-parameters.md)**：讓閘道根據工具呼叫的其中一個引數來路由這次呼叫。

有幾樣東西你可能理所當然會來這裡找，但它們其實放在實際會用到的地方：

* **MCP Apps**、**Skills** 和 **撰寫擴充功能** 都在 **[擴充功能](extensions.md)** 底下。
* **授權** 放在 **[執行與部署](../run/index.md)** 底下，因為伺服器部署在哪裡，就在哪裡保護它。
* **OAuth**、**身分斷言**、連接 **多個伺服器**，以及回應 **快取**，都在 **[用戶端](../client/index.md)** 底下。
* **多輪往返（multi-round-trip）請求** 和 **訂閱** 放在 **[在處理函式內部](../handlers/index.md)** 底下，因為兩者都是處理函式 **會做** 的事。
* **URI 範本** 放在 **[伺服器](../servers/index.md)** 底下，就在資源旁邊。
* **[協定版本](../protocol-versions.md)** 和 **[已棄用的功能](../deprecated.md)** 放在 **開始使用** 底下。

如果不確定自己需不需要這一節，那就是不需要。
