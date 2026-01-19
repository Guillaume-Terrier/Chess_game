# ======================= IMPORTS =======================
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import chess
import chess.engine
import chess.pgn
from PIL import Image, ImageTk
import os, platform, random, collections

# ======================= CONFIG =======================
SQUARE_SIZE = 80
BOARD_COLOR_1 = "#f0d9b5"
BOARD_COLOR_2 = "#b58863"
FONT = ("Arial", 11)

if platform.system() == "Windows":
    STOCKFISH_PATH = "C:\\Users\\gterrier\\Documents\\these\\chess_dda\\stockfish\\stockfish-windows-x86-64-avx2.exe"
else:
    STOCKFISH_PATH = "/usr/games/stockfish"

PIECE_IMAGES = {}

# ======================= ENGINE HELPERS =======================
def evaluate_move_for_score(board, move, engine, time_limit=0.12):
    b = board.copy()
    if move not in b.legal_moves:
        return 0
    b.push(move)
    info = engine.analyse(b, chess.engine.Limit(time=time_limit))
    score = info["score"].pov(not b.turn).score(mate_score=100000)
    return score or 0


def choose_move_matching_score(board, engine, target_cp, randomness=0.2):
    scored = []
    for mv in board.legal_moves:
        sc = evaluate_move_for_score(board, mv, engine)
        scored.append((mv, sc))

    if not scored:
        return None

    scored.sort(key=lambda x: abs(x[1] - target_cp))
    k = max(1, int(len(scored) * randomness))
    return random.choice(scored[:k])[0]


# ======================= GUI =======================
class ChessBoardUI(tk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.master.title("Adaptive Chess (IEEE DDA)")
        self.pack(fill=tk.BOTH, expand=True)

        self.board = chess.Board()
        self.last_move = None

        self.white_scores, self.black_scores = [], []
        self.last_white_score = None
        self.last_black_score = None

        self.select_players()
        self.build_ui()
        self.load_images()
        self.redraw()

        self.master.after(200, self.game_loop)

    # ======================= PLAYER SELECTION =======================
    def select_players(self):
        popup = tk.Toplevel(self)
        popup.title("Select Players")
        popup.grab_set()

        choices = ["Local User", "Our AI", "Concurrent AI", "Stockfish"]

        self.white_player = tk.StringVar(value=choices[0])
        self.black_player = tk.StringVar(value=choices[1])
        self.stockfish_level = tk.IntVar(value=5)

        def row(label, var):
            f = tk.Frame(popup)
            f.pack(pady=5)
            tk.Label(f, text=label).pack(side=tk.LEFT)
            ttk.Combobox(f, values=choices, textvariable=var, state="readonly").pack(side=tk.LEFT)

        row("White:", self.white_player)
        row("Black:", self.black_player)

        tk.Label(popup, text="Stockfish Level (if used)").pack()
        ttk.Spinbox(popup, from_=1, to=20, textvariable=self.stockfish_level).pack()

        tk.Button(popup, text="Start", command=popup.destroy).pack(pady=10)
        self.wait_window(popup)

    # ======================= UI =======================
    def build_ui(self):
        left = tk.Frame(self); left.pack(side=tk.LEFT, padx=10)
        right = tk.Frame(self); right.pack(side=tk.RIGHT, padx=10, fill=tk.Y)

        self.canvas = tk.Canvas(left, width=8*SQUARE_SIZE+40, height=8*SQUARE_SIZE)
        self.canvas.pack()

        tk.Button(left, text="New Game", command=self.new_game).pack()
        tk.Button(left, text="Resign", command=self.resign).pack()

        self.engine_label = tk.Label(right, text="", font=("Arial", 12))
        self.engine_label.pack()

        self.move_display = tk.Text(right, width=30, height=18, state="disabled")
        self.move_display.pack()

        tk.Label(right, text="Score Evolution").pack()
        self.graph = tk.Canvas(right, width=280, height=150, bg="white")
        self.graph.pack()

        self.canvas.bind("<ButtonRelease-1>", self.on_click)
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

    # ======================= DRAW =======================
    def load_images(self):
        for p in "rnbqkpRNBQKP":
            c = "w" if p.isupper() else "b"
            img = Image.open(f"assets/{c}_{p.lower()}.png").resize((SQUARE_SIZE,SQUARE_SIZE))
            PIECE_IMAGES[p] = ImageTk.PhotoImage(img)

    def redraw(self):
        self.canvas.delete("all")
        for r in range(8):
            for c in range(8):
                col = BOARD_COLOR_1 if (r+c)%2==0 else BOARD_COLOR_2
                self.canvas.create_rectangle(
                    c*SQUARE_SIZE+40, r*SQUARE_SIZE,
                    c*SQUARE_SIZE+40+SQUARE_SIZE, r*SQUARE_SIZE+SQUARE_SIZE,
                    fill=col
                )
        for sq in chess.SQUARES:
            p = self.board.piece_at(sq)
            if p:
                r,c = 7-chess.square_rank(sq), chess.square_file(sq)
                self.canvas.create_image(c*SQUARE_SIZE+40, r*SQUARE_SIZE,
                                         image=PIECE_IMAGES[p.symbol()], anchor=tk.NW)

    # ======================= GAME LOOP =======================
    def game_loop(self):
        if self.board.is_game_over():
            return

        side = "white" if self.board.turn else "black"
        player = self.white_player.get() if side == "white" else self.black_player.get()

        if player != "Local User":
            with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH) as engine:

                # --- Stockfish path ---
                if player == "Stockfish":
                    engine.configure({"Skill Level": self.stockfish_level.get()})
                    move = engine.play(self.board, chess.engine.Limit(time=0.1)).move

                # --- Our AI path ---
                elif player == "Our AI":
                    move = self.our_ai_move(engine)

                # --- Concurrent AI path ---
                elif player == "Concurrent AI":
                    move = self.concurrent_ai_move(engine)

                # Push the chosen move
                if move:
                    self.push_move(move)

        # Schedule the next loop
        self.master.after(200, self.game_loop)

    def our_ai_move(self, engine):
        """
        Our AI selects the move that results in a position
        closest to 0 centipawns (balanced position).
        """
        best_move = None
        best_score = float('inf')

        for move in self.board.legal_moves:
            temp_board = self.board.copy()
            temp_board.push(move)
            info = engine.analyse(temp_board, chess.engine.Limit(time=0.1))
            score = info["score"].pov(self.board.turn).score(mate_score=100000)
            if score is None:  # in case of mate, treat as extreme
                score = 100000 if temp_board.turn else -100000
            # pick the move with score closest to 0
            if abs(score) < abs(best_score):
                best_score = score
                best_move = move

        return best_move

    def concurrent_ai_move(self, engine):
        """
        Concurrent AI: dynamic difficulty adjustment based on the IEEE 2024 paper.
        """
        # Initialize player rating if not present
        if not hasattr(self, "player_rating"):
            self.player_rating = 0.5  # start neutral
            self.player_turns = 0

        # Get all legal moves with their evaluations
        move_scores = []
        for move in self.board.legal_moves:
            temp_board = self.board.copy()
            temp_board.push(move)
            info = engine.analyse(temp_board, chess.engine.Limit(time=0.1))
            score = info["score"].pov(self.board.turn).score(mate_score=100000)
            if score is None:
                score = 100000 if temp_board.turn else -100000
            move_scores.append((move, score))

        # Sort moves by score (best first)
        move_scores.sort(key=lambda x: x[1], reverse=self.board.turn)  # higher = better for white

        # --- Player move accuracy update ---
        if hasattr(self, "last_move"):
            # Get player accuracy relative to best and worst move
            last_score = evaluate_move_for_score(self.board, self.last_move, engine)
            best_score = move_scores[0][1]
            worst_score = move_scores[-1][1]
            if best_score != worst_score:
                accuracy = (last_score - worst_score) / (best_score - worst_score)
                accuracy = max(0, min(1, accuracy))
            else:
                accuracy = 0.5
            # Update player rating
            accuracy_multiplier = 2 + min((self.player_turns / 3.5), 8)
            self.player_rating = (self.player_rating * self.player_turns + accuracy * accuracy_multiplier) / (
                        self.player_turns + accuracy_multiplier)
            self.player_turns += 1

        # --- Determine AI move ---
        turn_number = len(self.board.move_stack)

        # Phase decision
        if turn_number < 8:
            phase = "familiarization"
        elif turn_number < 24:
            phase = "dynamic"
        else:
            phase = "settled"

        # Target score: familiarization → 0, dynamic/settled → based on player rating
        if phase == "familiarization":
            target_score = 0
            randomness = 0.3
        else:
            # Blend between 0 and best move based on player_rating and certainty
            target_score = self.player_rating * move_scores[0][1] + (1 - self.player_rating) * 0
            randomness = 0.2

        # Choose move closest to target_score
        scored_moves = sorted(move_scores, key=lambda x: abs(x[1] - target_score))
        k = max(1, int(len(scored_moves) * randomness))
        chosen_move = random.choice(scored_moves[:k])[0]

        return chosen_move

    # ======================= MOVES =======================
    def push_move(self, move):
        prev = self.board.copy()
        self.board.push(move)
        self.last_move = move

        with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH) as engine:
            sc = evaluate_move_for_score(prev, move, engine)
            if prev.turn:
                self.white_scores.append(sc); self.last_white_score = sc
            else:
                self.black_scores.append(sc); self.last_black_score = sc

        self.update_ui()

    # ======================= DRAG & DROP =======================
    def on_press(self, e):
        side = "white" if self.board.turn else "black"
        player = self.white_player.get() if side == "white" else self.black_player.get()
        if player != "Local User":
            return

        col = (e.x - 40) // SQUARE_SIZE
        row = e.y // SQUARE_SIZE
        if not (0 <= col < 8 and 0 <= row < 8):
            return
        sq = chess.square(col, 7 - row)
        piece = self.board.piece_at(sq)
        if piece and ((piece.color and side == "white") or (not piece.color and side == "black")):
            self.dragging_piece = piece
            self.dragging_from = sq
            r, c = 7 - chess.square_rank(sq), chess.square_file(sq)
            self.drag_image = self.canvas.create_image(
                e.x, e.y, image=PIECE_IMAGES[piece.symbol()], anchor=tk.CENTER
            )

    def on_motion(self, e):
        if hasattr(self, "drag_image") and self.drag_image:
            self.canvas.coords(self.drag_image, e.x, e.y)

    def on_release(self, e):
        if not hasattr(self, "dragging_piece") or not self.dragging_piece:
            return
        col = (e.x - 40) // SQUARE_SIZE
        row = e.y // SQUARE_SIZE
        if 0 <= col < 8 and 0 <= row < 8:
            to_sq = chess.square(col, 7 - row)
            move = chess.Move(self.dragging_from, to_sq)
            if move in self.board.legal_moves:
                self.push_move(move)
        # cleanup
        if hasattr(self, "drag_image") and self.drag_image:
            self.canvas.delete(self.drag_image)
        self.dragging_piece = None
        self.dragging_from = None
        self.drag_image = None
        self.redraw()
    def on_click(self, e):
        side = "white" if self.board.turn else "black"
        player = self.white_player.get() if side == "white" else self.black_player.get()
        if player != "Local User":
            return  # Only allow local user input on their turn

        col = (e.x - 40) // SQUARE_SIZE
        row = e.y // SQUARE_SIZE
        if not (0 <= col < 8 and 0 <= row < 8):
            return
        sq = chess.square(col, 7 - row)

        # Select piece if none selected
        if not hasattr(self, "selected_square") or self.selected_square is None:
            piece = self.board.piece_at(sq)
            if piece and ((piece.color and side == "white") or (not piece.color and side == "black")):
                self.selected_square = sq
                self.highlight_square(sq)
        else:
            move = chess.Move(self.selected_square, sq)
            if move in self.board.legal_moves:
                self.push_move(move)
            self.selected_square = None
            self.redraw()  # Remove highlights

    def highlight_square(self, sq):
        r, c = 7 - chess.square_rank(sq), chess.square_file(sq)
        self.redraw()
        self.canvas.create_rectangle(
            c * SQUARE_SIZE + 40, r * SQUARE_SIZE,
            c * SQUARE_SIZE + 40 + SQUARE_SIZE, r * SQUARE_SIZE + SQUARE_SIZE,
            outline="yellow", width=3
        )

    # ======================= UI UPDATES =======================
    def update_ui(self):
        self.redraw()
        self.engine_label.config(
            text=f"White: {self.last_white_score} CP | Black: {self.last_black_score} CP"
        )
        self.draw_graph()
        self.update_moves()

    def update_moves(self):
        self.move_display.config(state="normal")
        self.move_display.delete("1.0", tk.END)
        b = chess.Board()
        for i,m in enumerate(self.board.move_stack):
            s = b.san(m); b.push(m)
            if i%2==0: self.move_display.insert(tk.END, f"{i//2+1}. {s} ")
            else: self.move_display.insert(tk.END, f"{s}\n")
        self.move_display.config(state="disabled")

    def draw_graph(self):
        """
        Draw the magnitude of CP evaluations for White and Black moves.
        White in blue, Black in red. Black CP is converted to positive.
        Returns a tuple: (white_cp_list, black_cp_list)
        """
        c = self.graph
        c.delete("all")
        h = 150
        mid = 10  # bottom padding

        # If no moves yet, just return
        if not self.board.move_stack:
            return [], []

        # Use stored scores if available
        white_cp = [s for s in self.white_scores]
        black_cp = [s for s in self.black_scores]

        max_cp = max(100, max(white_cp + black_cp))  # scale graph

        def y(cp):
            """Convert CP magnitude to canvas Y coordinate (higher CP = higher line)"""
            return h - (cp / max_cp) * (h - 20)

        def x(i):
            """X position for move i"""
            return 10 + i * 10

        # Draw bottom line (0)
        c.create_line(0, h - 10, 280, h - 10, dash=(2, 2))

        # Draw White line (blue)
        for i in range(1, len(white_cp)):
            c.create_line(x(i - 1), y(white_cp[i - 1]), x(i), y(white_cp[i]), fill="blue", width=2)

        # Draw Black line (red)
        for i in range(1, len(black_cp)):
            c.create_line(x(i - 1), y(black_cp[i - 1]), x(i), y(black_cp[i]), fill="red", width=2)

        # Add legend
        c.create_rectangle(180, 10, 275, 35, fill="white", outline="black")
        c.create_line(185, 20, 205, 20, fill="blue", width=2)
        c.create_text(215, 20, text="White CP", anchor="w", fill="black")
        c.create_line(185, 30, 205, 30, fill="red", width=2)
        c.create_text(215, 30, text="Black CP", anchor="w", fill="black")

        return white_cp, black_cp

    # ======================= CONTROLS =======================
    def new_game(self):
        self.board.reset()
        self.white_scores.clear()
        self.black_scores.clear()
        self.last_move = None
        self.white_scores, self.black_scores = [], []
        self.last_white_score = None
        self.last_black_score = None
        self.update_ui()

    def resign(self):
        messagebox.showinfo("Game Over", "Game resigned")
        self.new_game()


# ======================= MAIN =======================
if __name__ == "__main__":
    root = tk.Tk()
    ChessBoardUI(root)
    root.mainloop()
