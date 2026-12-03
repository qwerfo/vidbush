

def test_a_drone_clip_with_its_own_title_card_counts_as_burned_in_text():
    from vidbush.judge.describe import with_burned_title
    from vidbush.models import Candidate
    c = Candidate(id="v", source="youtube", media="video", title="Winter Aerials of Coastal Alaska | 4K Drone Film")
    vis = {"look": "modern_digital", "text_in_frame": "December in Southeast Alaska 4K\nDJI MAVIC 4 PRO", "quality": []}
    assert "burned_in_subtitles" in with_burned_title(vis, c)["quality"]
    sign = {"look": "modern_digital", "text_in_frame": "WELCOME TO NOME", "quality": []}
    assert with_burned_title(sign, c)["quality"] == []  # a sign in the place is not a title card
    old = {"look": "black_and_white", "text_in_frame": "Pathe 4K restoration", "quality": []}
    assert with_burned_title(old, c)["quality"] == []
