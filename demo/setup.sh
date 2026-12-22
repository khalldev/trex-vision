#!/bin/bash
# Builds a fictional workspace for the demo: two git repos, a fake Claude Code session that
# edited some of their files, and a `rex` stub that points the pickers at that session.
# Usage: demo/setup.sh DIR, then run the pickers with HOME=DIR and PATH=DIR/bin:$PATH.
set -euo pipefail

home=${1:?usage: demo/setup.sh DIR}
rm -rf "$home"
ws="$home/projects/.worktree/cart-redesign"
android="$ws/shop-android"
ios="$ws/shop-ios"
cart="$android/app/src/main/java/com/example/shop/cart"
cart_test="$android/app/src/test/java/com/example/shop/cart"
session=00000000-0000-4000-8000-000000000001
git_() { git -c user.name=Demo -c user.email=demo@example.com -c init.defaultBranch=main "$@"; }

mkdir -p "$cart" "$cart_test" "$android/gradle" "$ios/Shop/Cart"

cat > "$cart/CartViewModel.kt" <<'KT'
package com.example.shop.cart

import androidx.lifecycle.ViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

data class CartItem(val name: String, val price: Long, val quantity: Int)

class CartViewModel : ViewModel() {
    private val items = MutableStateFlow(emptyList<CartItem>())
    val cart: StateFlow<List<CartItem>> = items

    fun add(item: CartItem) {
        items.value = items.value + item
    }

    fun total(): Long = items.value.sumOf { it.price * it.quantity }
}
KT
printf '# Shop for Android\n\nA sample shop app.\n' > "$android/README.md"
printf '[versions]\nkotlin = "2.1.0"\n' > "$android/gradle/libs.versions.toml"
cat > "$ios/Shop/Cart/CartView.swift" <<'SWIFT'
import SwiftUI

struct CartView: View {
    let items: [CartItem]

    var body: some View {
        List(items) { item in
            Text(item.name)
        }
    }
}
SWIFT
for repo in "$android" "$ios"; do
  git_ -C "$repo" init -q && git_ -C "$repo" add -A && git_ -C "$repo" commit -qm "chore: initial commit"
done

# Changes made by the fake Claude session.
printf '[versions]\nkotlin = "2.1.20"\n' > "$android/gradle/libs.versions.toml"
git_ -C "$android" commit -qam "chore: bump kotlin"
python3 - "$cart/CartViewModel.kt" <<'PY'
import sys
path = sys.argv[1]
text = open(path).read().replace(
    "    fun total(): Long = items.value.sumOf { it.price * it.quantity }\n",
    "    fun remove(name: String) {\n"
    "        items.value = items.value.filterNot { it.name == name }\n"
    "    }\n\n"
    "    fun total(discountPercent: Int = 0): Long {\n"
    "        val subtotal = items.value.sumOf { it.price * it.quantity }\n"
    "        return subtotal - subtotal * discountPercent.coerceIn(0, 100) / 100\n"
    "    }\n")
open(path, "w").write(text)
PY
cat > "$cart/CartScreen.kt" <<'KT'
package com.example.shop.cart

import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable

@Composable
fun CartScreen(items: List<CartItem>, total: Long) {
    LazyColumn {
        items(items) { item -> Text("${item.name} x${item.quantity}") }
        item { Text("Total: $total") }
    }
}
KT
cat > "$cart_test/CartViewModelTest.kt" <<'KT'
package com.example.shop.cart

import org.junit.Assert.assertEquals
import org.junit.Test

class CartViewModelTest {
    @Test
    fun totalAppliesDiscount() {
        val cart = CartViewModel()
        cart.add(CartItem("Mug", price = 50_000, quantity = 2))
        assertEquals(90_000, cart.total(discountPercent = 10))
    }
}
KT
cat > "$ios/Shop/Cart/CartView.swift" <<'SWIFT'
import SwiftUI

struct CartView: View {
    let items: [CartItem]

    var total: Int { items.reduce(0) { $0 + $1.price * $1.quantity } }

    var body: some View {
        List {
            ForEach(items) { item in
                Text("\(item.name) x\(item.quantity)")
            }
            Text("Total: \(total)").bold()
        }
    }
}
SWIFT

# A change made by hand, outside the session.
printf '# Shop for Android\n\nA sample shop app with a cart.\n' > "$android/README.md"

edit() {
  printf '{"type":"assistant","timestamp":"2026-01-01T10:%02d:00Z","cwd":"%s","message":{"content":[{"type":"tool_use","name":"Edit","input":{"file_path":"%s"}}]}}\n' "$1" "$android" "$2"
}
mkdir -p "$home/.claude/projects/demo"
{
  edit 1 "$android/gradle/libs.versions.toml"
  edit 2 "$cart/CartViewModel.kt"
  edit 3 "$cart/CartScreen.kt"
  edit 4 "$cart_test/CartViewModelTest.kt"
  edit 5 "$ios/Shop/Cart/CartView.swift"
} > "$home/.claude/projects/demo/$session.jsonl"

mkdir -p "$home/bin"
cat > "$home/bin/rex" <<REX
#!/bin/sh
case "\$*" in
  *program_resume_records*) echo '{"records":[{"program":"claude","cwd":"$android","command":["claude","--resume","$session"]}]}' ;;
  *pwd*) echo '{"pwd":"file://localhost$android"}' ;;
esac
REX
chmod +x "$home/bin/rex"
